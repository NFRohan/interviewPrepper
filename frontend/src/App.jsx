import { useState, useEffect, useRef, useCallback } from 'react';
import axios from 'axios';
import ReactMarkdown from 'react-markdown';
import Login from './Login';
import API_URL from './config';


function App() {
  const [token, setToken] = useState(localStorage.getItem('token'));
  const [user, setUser] = useState(localStorage.getItem('user'));
  const [darkMode, setDarkMode] = useState(localStorage.getItem('darkMode') === 'true');

  const [threads, setThreads] = useState([]);
  const [currentThreadId, setCurrentThreadId] = useState(null);

  const [url, setUrl] = useState('');
  const [plan, setPlan] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  // Chat state
  const [messages, setMessages] = useState([]);
  const [inputMessage, setInputMessage] = useState('');
  const messagesEndRef = useRef(null);

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  };

  useEffect(() => {
    scrollToBottom();
  }, [messages]);

  // Apply dark mode to document
  useEffect(() => {
    if (darkMode) {
      document.body.classList.add('dark-mode');
    } else {
      document.body.classList.remove('dark-mode');
    }
    localStorage.setItem('darkMode', darkMode);
  }, [darkMode]);

  const handleLogin = (accessToken, username) => {
    localStorage.setItem('token', accessToken);
    localStorage.setItem('user', username);
    setToken(accessToken);
    setUser(username);
  };

  const handleLogout = useCallback(() => {
    localStorage.removeItem('token');
    localStorage.removeItem('user');
    setToken(null);
    setUser(null);
    setThreads([]);
    setCurrentThreadId(null);
    setMessages([]);
    setPlan('');
  }, []);

  const toggleDarkMode = () => {
    setDarkMode(!darkMode);
  };

  const fetchThreads = useCallback(async () => {
    if (!token) return;
    try {
      const response = await axios.get(`${API_URL}/api/threads`, {
        headers: { Authorization: `Bearer ${token}` }
      });
      setThreads(response.data);
    } catch (err) {
      console.error("Failed to fetch threads", err);
      if (err.response?.status === 401) handleLogout();
    }
  }, [token, handleLogout]);

  // Fetch threads on mount if logged in
  useEffect(() => {
    if (token) {
      fetchThreads();
    }
  }, [token, fetchThreads]);

  const loadThread = async (threadId) => {
    setLoading(true);
    setError('');
    try {
      const response = await axios.get(`${API_URL}/api/threads/${threadId}`, {
        headers: { Authorization: `Bearer ${token}` }
      });
      setPlan(response.data.current_plan);
      setMessages(response.data.messages || []);
      setCurrentThreadId(threadId);
    } catch (err) {
      console.error('Error loading thread:', err);
      setError('Failed to load thread');
    } finally {
      setLoading(false);
    }
  };

  const handleNewChat = () => {
    setCurrentThreadId(null);
    setPlan('');
    setMessages([]);
    setUrl('');
    setError('');
  };

  const handleSendMessage = async (e) => {
    if (e) e.preventDefault();

    if (!inputMessage.trim() && !url) return;

    // If no thread selected, create new thread with URL
    if (!currentThreadId) {
      if (!url) {
        alert('Please enter a URL to start a new plan');
        return;
      }
      setLoading(true);
      setError('');
      setMessages(prev => [...prev, { role: 'user', content: `Generate plan for: ${url}` }]);

      try {
        const response = await axios.post(`${API_URL}/api/threads`, { url }, {
          headers: { Authorization: `Bearer ${token}` }
        });
        const newThread = response.data;
        setThreads(prev => [newThread, ...prev]);
        setCurrentThreadId(newThread.id);
        setPlan(newThread.current_plan);
        setMessages(newThread.messages || []);
      } catch (err) {
        console.error('Error creating thread:', err);
        setError(err.response?.data?.detail || 'Failed to create plan');
        setMessages(prev => [...prev, { role: 'error', content: 'Failed to generate plan.' }]);
      } finally {
        setLoading(false);
        setUrl('');
      }
      return;
    }

    // Existing thread - chat refinement
    const msg = inputMessage;
    setInputMessage('');
    setMessages(prev => [...prev, { role: 'user', content: msg }]);
    setLoading(true);

    try {
      const response = await axios.post(`${API_URL}/api/threads/${currentThreadId}/chat`, { message: msg }, {
        headers: { Authorization: `Bearer ${token}` }
      });
      setPlan(response.data.plan);
      setMessages(prev => [...prev, { role: 'assistant', content: response.data.reply }]);
    } catch (err) {
      console.error('Error sending message:', err);
      setMessages(prev => [...prev, { role: 'error', content: 'Failed to update plan.' }]);
    } finally {
      setLoading(false);
    }
  };

  const handleDownloadPDF = async () => {
    if (!currentThreadId) return;

    try {
      const response = await axios.get(
        `${API_URL}/api/threads/${currentThreadId}/download`,
        {
          headers: { Authorization: `Bearer ${token}` },
          responseType: 'blob'
        }
      );

      // Create a blob URL and trigger download
      const blob = new Blob([response.data], { type: 'application/pdf' });
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      const currentThread = threads.find(t => t.id === currentThreadId);
      const filename = currentThread
        ? `${currentThread.title.replace(/[^a-z0-9]/gi, '_').substring(0, 50)}.pdf`
        : `plan_${currentThreadId}.pdf`;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      window.URL.revokeObjectURL(url);
    } catch (err) {
      console.error('Error downloading PDF:', err);
      alert('Failed to download PDF');
    }
  };

  if (!token) {
    return <Login onLogin={handleLogin} />;
  }

  return (
    <div className="app-container">
      {/* Sidebar */}
      <div className="sidebar">
        <div className="sidebar-header">
          <h2>My Plans</h2>
          <button onClick={handleNewChat} className="new-chat-btn">+ New Plan</button>
        </div>
        <div className="thread-list">
          {threads.map(thread => (
            <div
              key={thread.id}
              className={`thread-item ${currentThreadId === thread.id ? 'active' : ''}`}
              onClick={() => loadThread(thread.id)}
            >
              <div className="thread-title">{thread.title}</div>
              <div className="thread-date">{new Date(thread.created_at).toLocaleDateString()}</div>
            </div>
          ))}
        </div>
        <div className="sidebar-footer">
          <div className="user-info">👤 {user}</div>
          <button onClick={toggleDarkMode} className="theme-toggle-btn">
            {darkMode ? '☀️ Light Mode' : '🌙 Dark Mode'}
          </button>
          <button onClick={handleLogout} className="logout-btn">Logout</button>
        </div>
      </div>

      {/* Chat Panel */}
      <div className="chat-panel">
        <header className="chat-header">
          <h2>💬 Assistant</h2>
        </header>

        <div className="messages-area">
          {!currentThreadId && messages.length === 0 && (
            <div className="welcome-message">
              <p>👋 Welcome! Paste a Job URL to create a new plan.</p>
            </div>
          )}

          {messages.map((msg, index) => (
            <div key={index} className={`message ${msg.role}`}>
              <div className="message-content">{msg.content}</div>
            </div>
          ))}

          {loading && (
            <div className="message assistant loading-msg">
              <div className="typing-indicator">
                <span></span><span></span><span></span>
              </div>
            </div>
          )}

          {error && (
            <div className="message error">
              <div className="message-content">Error: {error}</div>
            </div>
          )}

          <div ref={messagesEndRef} />
        </div>

        <form className="input-area" onSubmit={handleSendMessage}>
          <input
            type="text"
            value={currentThreadId ? inputMessage : url}
            onChange={(e) => currentThreadId ? setInputMessage(e.target.value) : setUrl(e.target.value)}
            placeholder={currentThreadId ? "Ask to change the plan..." : "Paste Job URL here..."}
            disabled={loading}
          />
          <button type="submit" disabled={loading || (!currentThreadId && !url.trim()) || (currentThreadId && !inputMessage.trim())}>
            {currentThreadId ? "Send" : "Generate"}
          </button>
        </form>
      </div>

      {/* Plan Panel */}
      <div className="plan-panel">
        <header className="plan-header">
          <div className="plan-header-content">
            <h2>📅 Learning Plan</h2>
            {currentThreadId && plan && (
              <button className="download-btn" onClick={handleDownloadPDF}>
                Download PDF
              </button>
            )}
          </div>
        </header>
        <div className="plan-content">
          {plan ? (
            <ReactMarkdown>{plan}</ReactMarkdown>
          ) : (
            <div className="empty-state">
              <p>{currentThreadId ? "No plan content available." : "Select a thread or create a new plan."}</p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

export default App;
