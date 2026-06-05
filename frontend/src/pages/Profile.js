import { useState } from 'react';
import { useOutletContext } from 'react-router-dom';
import api from '../api/axios';

export default function Profile() {
    const { currentUser, setCurrentUser } = useOutletContext();
    const [isEditing, setIsEditing] = useState(false);
    const [isLoading, setIsLoading] = useState(false);
    
    const [isCodeStep, setIsCodeStep] = useState(false);
    const [formData, setFormData] = useState({ ...currentUser, password: '', code: '' });
    const [message, setMessage] = useState('');

    const validatePassword = (pwd) => {
        if (!pwd) return ""; 
        if (pwd.length < 7) return "Пароль должен содержать минимум 7 символов.";
        if (!/\d/.test(pwd)) return "Пароль должен содержать хотя бы одну цифру.";
        if (!/[!@#$%^&*(),.?":{}|<>\-_]/.test(pwd)) return "Пароль должен содержать хотя бы один спецсимвол.";
        return "";
    };

    const validateEmailDomain = (email) => {
        const allowedDomains = ['gmail.com', 'mail.ru', 'yandex.ru'];
        const domain = email.split('@').pop().toLowerCase();
        if (!allowedDomains.includes(domain)) return "Разрешены только почты @gmail.com, @mail.ru, @yandex.ru";
        return "";
    };

    const handleSubmit = async (e) => {
        e.preventDefault();
        setMessage('');
        
        const emailError = validateEmailDomain(formData.email);
        if (emailError) { setMessage('Ошибка: ' + emailError); return; }

        const pwdError = validatePassword(formData.password);
        if (pwdError) { setMessage('Ошибка: ' + pwdError); return; }

        if (formData.email !== currentUser.email && !isCodeStep) {
            setIsLoading(true);
            try {
                await api.post('/register/send-code', { email: formData.email });
                setIsCodeStep(true);
                setMessage(`Инфо: Код подтверждения отправлен на новый адрес ${formData.email}`);
            } catch (err) {
                setMessage('Ошибка: Не удалось отправить код на новую почту.');
            }
            setIsLoading(false);
            return;
        }

        setIsLoading(true);
        try {
            const payload = { ...formData };
            if (!payload.password || payload.password.trim() === '') {
                delete payload.password;
            }

            const res = await api.put(`/staff/${currentUser.id_s}`, payload);
            setCurrentUser(res.data); 
            setIsEditing(false);
            setIsCodeStep(false);
            setMessage('Профиль успешно обновлен!');
            setTimeout(() => setMessage(''), 3000);
        } catch (err) {
            if (err.response?.data?.detail === 'email_code_required') {
                setIsCodeStep(true);
                setMessage('Ошибка: Необходим код подтверждения с новой почты.');
            } else {
                setMessage(`Ошибка: ${err.response?.data?.detail || 'Не удалось обновить профиль'}`);
            }
        }
        setIsLoading(false);
    };

    const inputStyle = { padding: '10px', borderRadius: '6px', border: '1px solid #cbd5e1', width: '100%', boxSizing: 'border-box', marginBottom: '15px' };
    const labelStyle = { display: 'block', marginBottom: '5px', fontWeight: 'bold', fontSize: '14px', color: '#475569' };

    return (
        <div style={{ maxWidth: '600px', margin: '0 auto', background: 'white', padding: '40px', borderRadius: '12px', boxShadow: '0 4px 6px -1px rgba(0,0,0,0.1)' }}>
            <style>{`@keyframes spin { 0% { transform: rotate(0deg); } 100% { transform: rotate(360deg); } }`}</style>
            
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', borderBottom: '2px solid #f1f5f9', paddingBottom: '15px', marginBottom: '20px' }}>
                <h2 style={{ margin: 0, color: '#0f172a' }}>Мой профиль</h2>
                {!isEditing && <button onClick={() => { setIsEditing(true); setFormData({ ...currentUser, password: '', code: '' }); setIsCodeStep(false); }} style={{ background: '#3b82f6', color: 'white', border: 'none', padding: '8px 16px', borderRadius: '6px', cursor: 'pointer', fontWeight: 'bold' }}>Редактировать</button>}
            </div>

            {message && <div style={{ padding: '10px', background: message.includes('Ошибка') ? '#fee2e2' : (message.includes('Инфо') ? '#e0f2fe' : '#dcfce7'), color: message.includes('Ошибка') ? '#991b1b' : (message.includes('Инфо') ? '#0369a1' : '#166534'), borderRadius: '6px', marginBottom: '20px' }}>{message.replace('Ошибка: ', '').replace('Инфо: ', '')}</div>}

            {isEditing ? (
                <form onSubmit={handleSubmit}>
                    <div style={{ display: 'flex', gap: '10px' }}>
                        <div style={{ flex: 1 }}><label style={labelStyle}>Фамилия</label><input maxLength="30" disabled={isCodeStep} value={formData.surname || ''} onChange={e => setFormData({...formData, surname: e.target.value})} required style={inputStyle}/></div>
                        <div style={{ flex: 1 }}><label style={labelStyle}>Имя</label><input maxLength="30" disabled={isCodeStep} value={formData.name || ''} onChange={e => setFormData({...formData, name: e.target.value})} required style={inputStyle}/></div>
                    </div>
                    <label style={labelStyle}>Отчество</label><input maxLength="30" disabled={isCodeStep} value={formData.patronymic || ''} onChange={e => setFormData({...formData, patronymic: e.target.value})} style={inputStyle}/>
                    
                    <label style={labelStyle}>Должность {currentUser.role !== 'admin' && '(только для чтения)'}</label>
                    <input maxLength="100" value={formData.position || ''} onChange={e => setFormData({...formData, position: e.target.value})} disabled={currentUser.role !== 'admin' || isCodeStep} style={{ ...inputStyle, background: currentUser.role !== 'admin' ? '#f8fafc' : 'white' }} required/>

                    <label style={labelStyle}>Телефон</label><input maxLength="11" disabled={isCodeStep} value={formData.phonenum || ''} onChange={e => setFormData({...formData, phonenum: e.target.value.replace(/\D/g, '')})} required style={inputStyle}/>
                    
                    <label style={labelStyle}>Email</label>
                    <input type="email" maxLength="100" value={formData.email || ''} onChange={e => setFormData({...formData, email: e.target.value})} disabled={isCodeStep} required style={inputStyle}/>
                    
                    <label style={labelStyle}>Логин {currentUser.role !== 'admin' && '(только для чтения)'}</label>
                    <input maxLength="50" value={formData.login || ''} onChange={e => setFormData({...formData, login: e.target.value})} disabled={currentUser.role !== 'admin' || isCodeStep} required style={{ ...inputStyle, background: currentUser.role !== 'admin' ? '#f8fafc' : 'white' }}/>
                    
                    <label style={labelStyle}>Новый пароль</label>
                    <input type="password" maxLength="255" disabled={isCodeStep} placeholder="Оставьте пустым, чтобы не менять" value={formData.password} onChange={e => setFormData({...formData, password: e.target.value})} style={inputStyle}/>
                    
                    {isCodeStep && (
                        <>
                            <label style={labelStyle}>Код из письма (с новой почты)</label>
                            <input type="text" maxLength="6" placeholder="Вставьте 6-значный код" value={formData.code} onChange={e => setFormData({...formData, code: e.target.value.replace(/\D/g, '')})} required style={{ ...inputStyle, background: '#fef3c7' }}/>
                        </>
                    )}

                    <div style={{ display: 'flex', gap: '10px', marginTop: '10px' }}>
                        <button type="submit" disabled={isLoading} style={{ flex: 1, display: 'flex', justifyContent: 'center', alignItems: 'center', gap: '10px', background: '#10b981', color: 'white', padding: '12px', border: 'none', borderRadius: '6px', cursor: 'pointer', fontWeight: 'bold' }}>
                            {isLoading && <div style={{ width: '16px', height: '16px', border: '2px solid transparent', borderTop: '2px solid white', borderRadius: '50%', animation: 'spin 1s linear infinite' }} />}
                            {isCodeStep ? 'Подтвердить код и сохранить' : 'Сохранить'}
                        </button>
                        <button type="button" onClick={() => { setIsEditing(false); setIsCodeStep(false); setFormData({...currentUser, password: '', code: ''}); setMessage(''); }} style={{ flex: 1, background: '#e2e8f0', color: '#475569', padding: '12px', border: 'none', borderRadius: '6px', cursor: 'pointer', fontWeight: 'bold' }}>
                            Отмена
                        </button>
                    </div>
                </form>
            ) : (
                <div style={{ fontSize: '16px', lineHeight: '2', wordBreak: 'break-word' }}>
                    <p><strong>ФИО:</strong> {currentUser.surname} {currentUser.name} {currentUser.patronymic}</p>
                    <p><strong>Должность:</strong> {currentUser.position}</p>
                    <p><strong>Права доступа:</strong> <span style={{ background: '#e0e7ff', color: '#3730a3', padding: '3px 8px', borderRadius: '4px', fontWeight: 'bold' }}>{currentUser.role}</span></p>
                    <p><strong>Телефон:</strong> {currentUser.phonenum}</p>
                    <p><strong>Email:</strong> {currentUser.email}</p>
                    <p><strong>Логин:</strong> {currentUser.login}</p>
                </div>
            )}
        </div>
    );
}
