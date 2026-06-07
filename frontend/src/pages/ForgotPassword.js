import { useState } from 'react';
import { useNavigate, Link } from 'react-router-dom';
import api from '../api/axios';

export default function ForgotPassword() {
    const [step, setStep] = useState(1);
    const [email, setEmail] = useState('');
    const [code, setCode] = useState('');
    const [password, setPassword] = useState('');
    const [confirmPassword, setConfirmPassword] = useState('');
    const [message, setMessage] = useState('');
    const [error, setError] = useState('');
    const navigate = useNavigate();

    const validatePassword = (pwd) => {
        if (pwd.length < 7 || pwd.length > 255) return false;
        const latinMatches = pwd.match(/[A-Za-z]/g);
        if (!latinMatches || latinMatches.length < 4) return false;
        if (!/\d/.test(pwd)) return false;
        if (!/[!@#$%^&*()_+={}\[\]:;"'<>,.?/\\|`~\-]/.test(pwd)) return false;
        return true;
    };

    const validateEmail = (v) => {
        if (v.length > 100) return false;
        return /^[A-Za-z0-9]+@(gmail\.com|yandex\.ru|mail\.ru)$/.test(v);
    };

    const handleSendCode = async (e) => {
        e.preventDefault();
        setError(''); setMessage('');
        
        if (!validateEmail(email)) {
            return setError('Укажите корректный Email (только латиница и цифры до @, домены: gmail.com, yandex.ru, mail.ru).');
        }

        try {
            await api.post('/password-recovery/send-code', { email });
            setMessage('Код восстановления отправлен на вашу почту');
            setStep(2);
        } catch (err) {
            setError(err.response?.data?.detail || 'Ошибка отправки кода');
        }
    };

    const handleResetPassword = async (e) => {
        e.preventDefault();
        setError(''); setMessage('');
        
        if (password !== confirmPassword) {
            return setError('Пароли не совпадают');
        }
        if (!validatePassword(password)) {
            return setError('Пароль должен быть от 7 до 255 символов, содержать минимум 4 латинские буквы, 1 цифру и 1 спецсимвол');
        }

        try {
            await api.post('/password-recovery/reset', { email, code, new_password: password });
            setMessage('Пароль успешно изменен. Перенаправление...');
            setTimeout(() => navigate('/login'), 2000);
        } catch (err) {
            setError(err.response?.data?.detail || 'Неверный код или ошибка сервера');
        }
    };

    const inputStyle = { padding: '12px', borderRadius: '6px', border: '1px solid #cbd5e1', width: '100%', boxSizing: 'border-box' };
    const btnStyle = { padding: '12px', background: '#3b82f6', color: 'white', border: 'none', borderRadius: '6px', cursor: 'pointer', fontWeight: 'bold', marginTop: '10px' };

    return (
        <div style={{ minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center', background: '#f1f5f9' }}>
            <div style={{ background: 'white', padding: '40px', borderRadius: '12px', boxShadow: '0 10px 25px rgba(0,0,0,0.05)', width: '100%', maxWidth: '400px' }}>
                <h2 style={{ textAlign: 'center', marginBottom: '25px', color: '#0f172a' }}>Восстановление пароля</h2>
                {error && <p style={{ color: '#ef4444', textAlign: 'center', marginBottom: '15px' }}>{error}</p>}
                {message && <p style={{ color: '#10b981', textAlign: 'center', marginBottom: '15px' }}>{message}</p>}
                
                {step === 1 ? (
                    <form onSubmit={handleSendCode} style={{ display: 'flex', flexDirection: 'column', gap: '15px' }}>
                        <input type="email" placeholder="Введите ваш Email" maxLength="100" value={email} onChange={e => setEmail(e.target.value)} required style={inputStyle}/>
                        <button type="submit" style={btnStyle}>Отправить код</button>
                    </form>
                ) : (
                    <form onSubmit={handleResetPassword} style={{ display: 'flex', flexDirection: 'column', gap: '15px' }}>
                        <input type="text" placeholder="Код из письма" value={code} onChange={e => setCode(e.target.value.replace(/\D/g, '').slice(0, 6))} required style={inputStyle}/>
                        <input type="password" placeholder="Новый пароль" maxLength="255" value={password} onChange={e => setPassword(e.target.value)} required style={inputStyle}/>
                        <input type="password" placeholder="Повторите пароль" maxLength="255" value={confirmPassword} onChange={e => setConfirmPassword(e.target.value)} required style={inputStyle}/>
                        <div style={{ fontSize: '12px', color: '#64748b' }}>Мин. 7 символов, 4 лат. буквы, 1 цифра, 1 спецсимвол.</div>
                        <button type="submit" style={btnStyle}>Изменить пароль</button>
                    </form>
                )}
                <p style={{ textAlign: 'center', marginTop: '20px' }}>
                    <Link to="/login" style={{ color: '#64748b', textDecoration: 'none', fontWeight: 'bold' }}>Вернуться ко входу</Link>
                </p>
            </div>
        </div>
    );
}
