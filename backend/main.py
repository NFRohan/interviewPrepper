from fastapi import FastAPI, HTTPException, Depends, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import BaseModel, Field
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from typing import List, Optional
import datetime
import markdown
from xhtml2pdf import pisa
from io import BytesIO
from fastapi.responses import StreamingResponse
from jose import JWTError, jwt

from logic import generate_plan, refine_plan
from database import init_db, get_db, Thread, Message, User
from auth import verify_password, get_password_hash, create_access_token, SECRET_KEY, ALGORITHM

app = FastAPI(title="Interview Prep Helper")

# Allow CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize DB on startup
@app.on_event("startup")
def on_startup():
    init_db()

# Pydantic Models
class UserCreate(BaseModel):
    username: str
    password: str

class Token(BaseModel):
    access_token: str
    token_type: str

class JobRequest(BaseModel):
    url: str

class ChatRequest(BaseModel):
    message: str

class MessageSchema(BaseModel):
    role: str
    content: str
    created_at: datetime.datetime

    class Config:
        from_attributes = True

class ThreadSchema(BaseModel):
    id: str
    title: str
    current_plan: str
    created_at: datetime.datetime
    messages: List[MessageSchema] = Field(default_factory=list)

    class Config:
        from_attributes = True

class ThreadListSchema(BaseModel):
    id: str
    title: str
    created_at: datetime.datetime

    class Config:
        from_attributes = True

# Auth Dependency
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="api/token")

def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception
    user = db.query(User).filter(User.username == username).first()
    if user is None:
        raise credentials_exception
    return user

# Endpoints

@app.post("/api/register", response_model=Token)
def register(user: UserCreate, db: Session = Depends(get_db)):
    db_user = db.query(User).filter(User.username == user.username).first()
    if db_user:
        raise HTTPException(status_code=400, detail="Username already registered")
    
    hashed_password = get_password_hash(user.password)
    new_user = User(username=user.username, hashed_password=hashed_password)
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    
    access_token = create_access_token(data={"sub": new_user.username})
    return {"access_token": access_token, "token_type": "bearer"}

@app.post("/api/token", response_model=Token)
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == form_data.username).first()
    if not user or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    access_token = create_access_token(data={"sub": user.username})
    return {"access_token": access_token, "token_type": "bearer"}

@app.get("/api/threads", response_model=List[ThreadListSchema])
def get_threads(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    threads = db.query(Thread).filter(Thread.user_id == current_user.id).order_by(Thread.created_at.desc()).all()
    return threads

@app.post("/api/threads", response_model=ThreadSchema)
def create_thread(request: JobRequest, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    print(f"Creating thread for URL: {request.url}")
    if not request.url:
        raise HTTPException(status_code=400, detail="URL is required")
    
    try:
        # Generate initial plan
        result = generate_plan(request.url)
        plan_content = result["plan"]
        job_title = result["title"]
        
        # Create Thread
        new_thread = Thread(
            title=job_title,
            current_plan=plan_content,
            user_id=current_user.id
        )
        db.add(new_thread)
        db.commit()
        db.refresh(new_thread)
        
        # Add initial system message (optional, or just rely on the plan field)
        # Let's add a welcome message
        welcome_msg = Message(
            thread_id=new_thread.id,
            role="assistant",
            content="Plan generated! You can now chat with me to refine it."
        )
        db.add(welcome_msg)
        db.commit()
        db.refresh(new_thread)
        
        return new_thread
    except Exception as e:
        print(f"Error creating thread: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/threads/{thread_id}", response_model=ThreadSchema)
def get_thread(thread_id: str, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    thread = db.query(Thread).filter(Thread.id == thread_id).first()
    if not thread:
        raise HTTPException(status_code=404, detail="Thread not found")
    # Ensure user owns the thread
    if thread.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized to access this thread")
    return thread

@app.post("/api/threads/{thread_id}/chat")
def chat_refine(thread_id: str, request: ChatRequest, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    thread = db.query(Thread).filter(Thread.id == thread_id).first()
    if not thread:
        raise HTTPException(status_code=404, detail="Thread not found")
    
    # Ensure user owns the thread
    if thread.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized to access this thread")
    
    # Save user message
    user_msg = Message(thread_id=thread.id, role="user", content=request.message)
    db.add(user_msg)
    db.commit()
    
    try:
        updated_plan = refine_plan(thread.current_plan, request.message)
        
        # Update thread plan
        thread.current_plan = updated_plan
        
        # Save assistant response
        assistant_msg = Message(thread_id=thread.id, role="assistant", content="Plan updated based on your feedback.")
        db.add(assistant_msg)
        db.commit()
        
        return {"plan": updated_plan, "reply": "Plan updated based on your feedback."}
    except Exception as e:
        # Log error message
        error_msg = Message(thread_id=thread.id, role="error", content=f"Error: {str(e)}")
        db.add(error_msg)
        db.commit()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/threads/{thread_id}/download")
def download_pdf(thread_id: str, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    thread = db.query(Thread).filter(Thread.id == thread_id).first()
    if not thread:
        raise HTTPException(status_code=404, detail="Thread not found")
    
    # Ensure user owns the thread
    if thread.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized to access this thread")
    
    # Convert Markdown to HTML
    html_content = markdown.markdown(thread.current_plan)
    
    # Sanitize common problematic characters for xhtml2pdf
    replacements = {
        "\u2013": "-",   # en dash
        "\u2014": "--",  # em dash
        "\u2018": "'",   # left single quote
        "\u2019": "'",   # right single quote
        "\u201c": '"',   # left double quote
        "\u201d": '"',   # right double quote
        "\u2022": "*",   # bullet
        "…": "...",      # ellipsis
        "\u2011": "-",   # non-breaking hyphen
    }
    for char, replacement in replacements.items():
        html_content = html_content.replace(char, replacement)
    
    # Add some basic styling for the PDF
    # Note: xhtml2pdf has limited font support. We use a standard font and ensure encoding is set.
    styled_html = f"""
    <html>
    <head>
        <meta charset="UTF-8">
        <style>
            @page {{
                size: a4 portrait;
                margin: 2cm;
            }}
            body {{ 
                font-family: Helvetica, Arial, sans-serif; 
                font-size: 12pt; 
                line-height: 1.5;
            }}
            h1 {{ color: #2563eb; font-size: 24pt; margin-bottom: 20px; }}
            h2 {{ color: #1e293b; border-bottom: 1px solid #e2e8f0; padding-bottom: 5px; margin-top: 20px; font-size: 18pt; }}
            h3 {{ color: #334155; font-size: 14pt; margin-top: 15px; }}
            a {{ color: #2563eb; text-decoration: none; }}
            ul {{ margin-bottom: 10px; }}
            li {{ margin-bottom: 5px; }}
            p {{ margin-bottom: 10px; }}
        </style>
    </head>
    <body>
        {html_content}
    </body>
    </html>
    """
    
    # Generate PDF
    pdf_buffer = BytesIO()
    pisa_status = pisa.CreatePDF(styled_html, dest=pdf_buffer)
    
    if pisa_status.err:
        raise HTTPException(status_code=500, detail="Error generating PDF")
    
    pdf_buffer.seek(0)
    
    # Sanitize filename to only contain ASCII characters safe for HTTP headers
    import re
    safe_title = thread.title[:30]  # Limit length first
    # Replace special characters with safe equivalents
    safe_title = safe_title.replace(' ', '_')
    # Remove or replace non-ASCII characters
    safe_title = re.sub(r'[^\w\-.]', '', safe_title)  # Keep only alphanumeric, underscore, hyphen, dot
    filename = f"plan_{safe_title}.pdf" if safe_title else "plan.pdf"
    
    return StreamingResponse(
        pdf_buffer, 
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )

@app.get("/health")
def health_check():
    return {"status": "ok"}
