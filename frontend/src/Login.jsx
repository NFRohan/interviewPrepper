import React, { useState } from 'react';
import axios from 'axios';
import API_URL from './config';

function Login({ onLogin }) {
    const [isRegistering, setIsRegistering] = useState(false);
    const [username, setUsername] = useState('');
    const [password, setPassword] = useState('');
    const [error, setError] = useState('');

    const handleSubmit = async (e) => {
        e.preventDefault();
        setError('');
        console.log("Submitting login form...");

        try {
            if (isRegistering) {
                await axios.post(`${API_URL}/api/register`, {
                    username,
                    password
                });
                setIsRegistering(false);
            } else {
                const formData = new FormData();
                formData.append('username', username);
                formData.append('password', password);

                const response = await axios.post(`${API_URL}/api/token`, formData);
                onLogin(response.data.access_token, username);
            }
        } catch (err) {
            console.error('Auth error:', err);
            const msg = err.response?.data?.detail || err.message || 'Authentication failed';
            setError(msg);
        }
    };

    return (
        <div className="login-container">
            <div className="login-card">
                <h2>{isRegistering ? 'Create Account' : 'Welcome Back'}</h2>
                {error && <div className="error-message">{error}</div>}

                <form onSubmit={handleSubmit}>
                    <div className="form-group">
                        <label>Username</label>
                        <input
                            type="text"
                            value={username}
                            onChange={(e) => setUsername(e.target.value)}
                            required
                        />
                    </div>

                    <div className="form-group">
                        <label>Password</label>
                        <input
                            type="password"
                            value={password}
                            onChange={(e) => setPassword(e.target.value)}
                            required
                        />
                    </div>

                    <button type="submit" className="auth-btn">
                        {isRegistering ? 'Sign Up' : 'Log In'}
                    </button>
                </form>

                <p className="auth-switch">
                    {isRegistering ? 'Already have an account?' : "Don't have an account?"}
                    <span onClick={() => setIsRegistering(!isRegistering)}>
                        {isRegistering ? ' Log In' : ' Sign Up'}
                    </span>
                </p>
            </div>
        </div>
    );
}

export default Login;
