import os
from langchain_openai import ChatOpenAI
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain.agents import create_agent
from langchain.tools import tool
from firecrawl import Firecrawl
from tavily import TavilyClient
from dotenv import load_dotenv
from langsmith import uuid7

id = uuid7()
load_dotenv()

# LLM Provider Configuration
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "openai").lower()
LLM_MODEL = os.getenv("LLM_MODEL", "gpt-5.1")
LLM_TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0.2"))

# Initialize Clients
# Note: Ensure FIRECRAWL_API_KEY, TAVILY_API_KEY, and appropriate LLM API keys are in .env
try:
    firecrawl = Firecrawl(api_key=os.getenv("FIRECRAWL_API_KEY"))
    tavily = TavilyClient(api_key=os.getenv("TAVILY_API_KEY"))
except Exception as e:
    print(f"Warning: Clients not initialized. Check API keys. {e}")

@tool
def scrape_job_posting(url: str) -> str:
    """
    Scrapes the content of a job posting from a given URL using FireCrawl.
    Useful for getting the detailed requirements and description of a job.
    """
    print(f"Tool called: scrape_job_posting with url={url}")
    try:
        scrape_result = firecrawl.scrape(url,  formats=["markdown"])
        print("Firecrawl scrape completed")
        if hasattr(scrape_result, 'markdown'):
            return scrape_result.markdown
        elif isinstance(scrape_result, dict):
            return scrape_result.get('markdown', 'No content found.')
        else:
            return str(scrape_result)
    except Exception as e:
        print(f"Firecrawl error: {e}")
        return f"Error scraping URL: {str(e)}"

@tool
def search_learning_resources(query: str) -> str:
    """
    Searches for learning resources, courses, and articles using Tavily.
    Useful for finding specific study materials for skills.
    """
    print(f"Tool called: search_learning_resources with query={query}")
    try:
        # include_answer=True ensures we get the 'answer' field from your JSON
        response = tavily.search(
            query=query, 
            search_depth="advanced", 
            max_results=5, 
            include_answer=True
        )
        print("Tavily search completed")

        # 1. Extract Tavily's direct answer (Highly valuable context)
        # This corresponds to the "answer" key in your JSON
        tavily_summary = response.get("answer", "")

        # 2. Extract results list
        results = response.get("results", [])
        
        # 3. Format the output
        # We combine the direct answer + the specific links
        formatted_output = []
        
        if tavily_summary:
            formatted_output.append(f"### Overview:\n{tavily_summary}\n")

        formatted_output.append("### Resources:")
        
        for r in results:
            title = r.get('title', 'No Title')
            url = r.get('url', '#')
            content = r.get('content', 'No description available.')
            formatted_output.append(f"- [{title}]({url}): {content}")

        return "\n".join(formatted_output)

    except Exception as e:
        print(f"Tavily error: {e}")
        return f"Error searching resources: {str(e)}"


def get_llm(temperature: float = None):
    """
    Factory function to create an LLM instance based on environment configuration.
    Supports: openai, gemini, openrouter
    """
    temp = temperature if temperature is not None else LLM_TEMPERATURE
    
    if LLM_PROVIDER == "openai":
        return ChatOpenAI(
            model=LLM_MODEL,
            temperature=temp,
            api_key=os.getenv("OPENAI_API_KEY")
        )
    
    elif LLM_PROVIDER == "gemini":
        return ChatGoogleGenerativeAI(
            model=LLM_MODEL,
            temperature=temp,
            google_api_key=os.getenv("GOOGLE_API_KEY")
        )
    
    elif LLM_PROVIDER == "openrouter":
        # OpenRouter uses OpenAI-compatible API
        return ChatOpenAI(
            model=LLM_MODEL,
            temperature=temp,
            api_key=os.getenv("OPENROUTER_API_KEY"),
            base_url="https://openrouter.ai/api/v1"
        )
    
    else:
        raise ValueError(f"Unsupported LLM provider: {LLM_PROVIDER}. Use 'openai', 'gemini', or 'openrouter'.")

        
def get_agent():
    llm = get_llm(temperature=0.2)
    
    tools = [scrape_job_posting, search_learning_resources]
    
    system_prompt = (
         "You are an expert Career Coach and Learning Strategist. "
         "Your goal is to create a highly personalized, detailed **30-Day Interview Prep & Learning Plan** for a user based on a specific job posting.\n\n"
         "Process:\n"
         "1. **Scrape** the job posting URL provided by the user to understand the role, key skills, and requirements.\n"
         "2. **Analyze** the requirements to identify technical skills, soft skills, and domain knowledge needed.\n"
         "3. **Search** for high-quality learning resources (documentation, courses, tutorials, articles) for the identified key skills using the search tool.\n"
         "4. **Generate** a structured 30-day plan. The plan should be broken down by weeks (Week 1-4) and days.\n"
         "   - Each day should have specific topics to cover and **links to the resources** you found.\n"
         "   - Include a section on 'Interview Prep' (mock questions, behavioral prep) in the final week.\n\n"
         "Format the output in clean Markdown.\n"
         "IMPORTANT: The very first line of your response MUST be the Job Title as a level 1 header, e.g. '# Senior Software Engineer'. Do not add any other text before this header."
    )
    
    agent = create_agent(llm, tools, system_prompt=system_prompt)
    return agent

def generate_plan(url: str):
    print(f"generate_plan called for {url}")
    try:
        agent = get_agent()
        print("Agent initialized, invoking...")
        # The new agent.invoke expects a dictionary with "messages"
        result = agent.invoke({
            "messages": [{"role": "user", "content": f"Create a 30-day learning plan for this job: {url}"}]
        })
        print("Agent invocation complete")
        
        # The result from the graph-based agent typically contains the state.
        # The final message from the AI should be the last message in the 'messages' list.
        messages = result["messages"]
        last_message = messages[-1]
        content = last_message.content
        
        # Extract title from the first line
        lines = content.strip().split('\n')
        title = "New Plan"
        if lines and lines[0].startswith('# '):
            title = lines[0].replace('# ', '').strip()
            
        return {"plan": content, "title": title}
    except Exception as e:
        print(f"Error in generate_plan: {e}")
        raise e

def refine_plan(current_plan: str, user_feedback: str):
    print(f"refine_plan called with feedback: {user_feedback}")
    try:
        print("Initializing LLM with temperature 0.5...")
        llm = get_llm(temperature=0.5)
        print(f"LLM initialized: {LLM_PROVIDER}/{LLM_MODEL}")
        
        # We don't necessarily need the search tools for refinement if we are just adjusting the schedule or focus,
        # but keeping them might be useful if the user asks to add something new. 
        # For simplicity and speed, let's try without tools first, or just use the LLM to rewrite.
        # If we need to search again, we might need a more complex agent. 
        # Let's stick to the agent for consistency and power.
        
        tools = [scrape_job_posting, search_learning_resources]
        print("Tools loaded: scrape_job_posting, search_learning_resources")
        
        system_prompt = (
            "You are an expert Career Coach and Learning Strategist. "
            "You have already created a learning plan for the user. "
            "Your goal is to **modify and refine** the existing plan based on the user's feedback.\n\n"
            "Process:\n"
            "1. Review the **Current Plan** and the **User Feedback**.\n"
            "2. Make the necessary adjustments to the plan. Keep the structure similar (Markdown) unless requested otherwise.\n"
            "3. Return the **Updated Plan** in clean Markdown.\n"
            "4. Do NOT return just the changes. Return the FULL updated plan."
        )
        
        print("Creating refinement agent...")
        agent = create_agent(llm, tools, system_prompt=system_prompt)
        print("Agent created successfully")
        
        print("Invoking agent to refine plan...")
        print("This may take 30-60 seconds depending on the complexity...")
        result = agent.invoke({
            "messages": [
                {"role": "user", "content": f"Here is the current plan:\n\n{current_plan}\n\nUser Feedback: {user_feedback}\n\nPlease update the plan."}
            ]
        })
        print("Agent invocation complete")
        
        print("Extracting refined plan from agent response...")
        messages = result["messages"]
        last_message = messages[-1]
        refined_content = last_message.content
        print(f"Refined plan extracted successfully ({len(refined_content)} characters)")
        
        return refined_content
        
    except Exception as e:
        print(f"Error in refine_plan: {e}")
        raise e
