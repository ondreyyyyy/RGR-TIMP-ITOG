import { useState } from 'react';
import { useNavigate, Link } from 'react-router-dom';
import api from '../api/axios';

export default function Register() {
    const navigate = useNavigate();
    const [error, setError] = useState('');
    const [info, setInfo] = useState('');
    const [isCodeStep, setIsCodeStep] = useState(false);
    
    const [formData, setFormData] = useState({ 
        surname: '', name: '', patronymic: '', position: '', 
        phonenum: '', login: '', email: '', password: '', role: 'user', code: '' 
    });

    const validateForm = () => {
        const cyrillicStrict = /^[А-Яа-яЁё]+$/;
        const cyrillicExtended = /^[А-Яа-яЁё\s-]+$/;
        
        if (!cyrillicStrict.test(formData.surname)) return "Фамилия должна содержать только кириллицу (без пробелов).";
        if (formData.surname.length > 30) return "Фамилия максимум 30 символов.";
        
        if (!cyrillicStrict.test(formData.name)) return "Имя должно содержать только кириллицу (без пробелов).";
        if (formData.name.length > 30) return "Имя максимум 30 символов.";
        
        if (formData.patronymic) {
            if (!cyrillicStrict.test(formData.patronymic)) return "Отчество должно содержать только кириллицу.";
            if (formData.patronymic.length > 30) return "Отчество максимум 30 символов.";
        }
        
        if (!cyrillicExtended.test(formData.position)) return "Должность должна содержать только кириллицу.";
        if (formData.position.length > 100) return "Должность максимум 100 символов.";
        
        if (!/^7\d{10}$/.test(formData.phonenum)) return "Номер телефона должен содержать 11 цифр и начинаться с 7.";
        
        if (!/^[A-Za-z0-9]+$/.test(formData.login)) return "Логин должен содержать только латиницу или числа.";
        if (formData.login.length > 50) return "Логин максимум 50 символов.";
        
        if (!/^[A-Za-z0-9]+@(gmail\.com|yandex\.ru|mail\.ru)$/.test(formData.email)) {
            return "Email: только латинские буквы и числа до @, строго домены @gmail.com, @yandex.ru, @mail.ru.";
        }
        if (formData.email.length > 100) return "Email максимум 100 символов.";

        const pwd = formData.password;
        if (pwd.length < 7 || pwd.length > 255) return "Пароль должен содержать от 7 до 255 символов.";
        if (!/^[A-Za-z0-9!@#$%^&*()_+={}\[\]:;"'<>,.?/\\|`~\-]+$/.test(pwd)) return "Пароль должен содержать только латиницу, числа и спецсимволы.";
        
        const latinMatches = pwd.match(/[A-Za-z]/g);
        if (!latinMatches || latinMatches.length < 4) return "Пароль должен содержать минимум 4 латинские буквы.";
        if (!/\d/.test(pwd)) return "Пароль должен содержать минимум 1 цифру.";
        if (!/[!@#$%^&*()_+={}\[\]:;"'<>,.?/\\|`~\-]/.test(pwd)) return "Пароль должен содержать минимум 1 спецсимвол.";
        
        return "";
    };

    const handleSendCode = async (e) => {
        e.preventDefault();
        setError('');
        setInfo('');

        const validationError = validateForm();
        if (validationError) {
            setError(validationError);
            return;
        }

        try {
            await api.post('/register/send-code', { email: formData.email });
            setIsCodeStep(true);
            setInfo('Код подтверждения отправлен на вашу почту!');
        } catch (err) {
            setError(err.response?.data?.detail || 'Ошибка отправки кода');
        }
    };

    const handleRegister = async (e) => {
        e.preventDefault();
        setError('');
        try {
            await api.post('/register', formData);
            alert('Регистрация прошла успешно! Теперь войдите в аккаунт.'); 
            navigate('/login');
        } catch (err) {
            setError(err.response?.data?.detail || 'Неверный код или ошибка регистрации');
        }
    };

    const inputStyle = { padding: '10px', borderRadius: '6px', border: '1px solid #cbd5e1', width: '100%', boxSizing: 'border-box' };

    return (
        <div style={{ minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center', background: '#f1f5f9', padding: '20px', boxSizing: 'border-box' }}>
            <div style={{ background: 'white', padding: '40px', borderRadius: '12px', boxShadow: '0 10px 25px rgba(0,0,0,0.05)', width: '100%', maxWidth: '450px' }}>
                <h2 style={{ textAlign: 'center', marginBottom: '25px', color: '#0f172a' }}>Регистрация сотрудника</h2>
                {error && <p style={{ color: '#ef4444', textAlign: 'center', marginBottom: '15px', background: '#fee2e2', padding: '10px', borderRadius: '6px', wordBreak: 'break-word' }}>{error}</p>}
                {info && <p style={{ color: '#10b981', textAlign: 'center', marginBottom: '15px', background: '#d1fae5', padding: '10px', borderRadius: '6px', wordBreak: 'break-word' }}>{info}</p>}
                
                {!isCodeStep ? (
                    <form onSubmit={handleSendCode} style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
                        <div style={{ display: 'flex', gap: '10px' }}>
                            <input placeholder="Фамилия" maxLength="30" value={formData.surname} onChange={e => setFormData({...formData, surname: e.target.value})} required style={inputStyle}/>
                            <input placeholder="Имя" maxLength="30" value={formData.name} onChange={e => setFormData({...formData, name: e.target.value})} required style={inputStyle}/>
                        </div>
                        <input placeholder="Отчество" maxLength="30" value={formData.patronymic} onChange={e => setFormData({...formData, patronymic: e.target.value})} style={inputStyle}/>
                        <input placeholder="Должность" maxLength="100" value={formData.position} onChange={e => setFormData({...formData, position: e.target.value})} required style={inputStyle}/>
                        <input placeholder="Телефон (только цифры)" maxLength="11" value={formData.phonenum} onChange={e => setFormData({...formData, phonenum: e.target.value.replace(/\D/g, '')})} required style={inputStyle}/>
                        <input type="email" placeholder="Email (только @gmail.com, @mail.ru, @yandex.ru)" maxLength="100" value={formData.email} onChange={e => setFormData({...formData, email: e.target.value})} required style={inputStyle}/>
                        <input placeholder="Логин" maxLength="50" value={formData.login} onChange={e => setFormData({...formData, login: e.target.value})} required style={inputStyle}/>
                        <input type="password" placeholder="Пароль" maxLength="255" value={formData.password} onChange={e => setFormData({...formData, password: e.target.value})} required style={inputStyle}/>
                        
                        <button type="submit" style={{ padding: '12px', background: '#3b82f6', color: 'white', border: 'none', borderRadius: '6px', cursor: 'pointer', fontWeight: 'bold', marginTop: '10px' }}>
                            Получить код на почту
                        </button>
                    </form>
                ) : (
                    <form onSubmit={handleRegister} style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
                        <input placeholder="Код из email" value={formData.code} onChange={e => setFormData({...formData, code: e.target.value.replace(/\D/g, '').slice(0,6)})} required style={inputStyle}/>
                        <button type="submit" style={{ padding: '12px', background: '#10b981', color: 'white', border: 'none', borderRadius: '6px', cursor: 'pointer', fontWeight: 'bold' }}>
                            Подтвердить и зарегистрироваться
                        </button>
                        <button type="button" onClick={() => setIsCodeStep(false)} style={{ padding: '12px', background: '#e2e8f0', color: '#475569', border: 'none', borderRadius: '6px', cursor: 'pointer', fontWeight: 'bold' }}>
                            Назад
                        </button>
                    </form>
                )}
                
                <p style={{ textAlign: 'center', marginTop: '20px', color: '#64748b' }}>
                    Уже есть аккаунт? <Link to="/login" style={{ color: '#3b82f6', fontWeight: 'bold', textDecoration: 'none' }}>Войти</Link>
                </p>
            </div>
        </div>
    );
}
