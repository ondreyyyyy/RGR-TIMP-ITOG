import { useState, useEffect } from 'react';
import { useOutletContext, Navigate } from 'react-router-dom';
import api from '../api/axios';

export default function Backups() {
    const { currentUser } = useOutletContext();
    const isAdmin = currentUser.role === 'admin';

    const getNovosibirskDateString = () => {
        const d = new Date(new Date().toLocaleString("en-US", {timeZone: "Asia/Novosibirsk"}));
        return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
    };
    const minDateStr = "2000-01-01";
    const maxDateStr = getNovosibirskDateString();

    const [backups, setBackups] = useState([]);
    const [totalBackups, setTotalBackups] = useState(0);
    const [startDate, setStartDate] = useState('');
    const [endDate, setEndDate] = useState('');
    const [page, setPage] = useState(1);
    const [limit] = useState(10);
    const [isLoading, setIsLoading] = useState(false);
    const [actionLoading, setActionLoading] = useState(false);
    const [message, setMessage] = useState('');
    const [error, setError] = useState('');

    useEffect(() => {
        if (isAdmin) fetchBackups();
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [isAdmin, page]);

    useEffect(() => {
        if (startDate === '' && endDate === '') {
             if (isAdmin) fetchBackups();
        }
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [startDate, endDate]);

    const fetchBackups = async () => {
        setIsLoading(true);
        try {
            let url = `/backups/?skip=${(page - 1) * limit}&limit=${limit}`;
            if (startDate) url += `&start_date=${startDate}`;
            if (endDate) url += `&end_date=${endDate}`;
            const res = await api.get(url);
            setBackups(res.data.items || []);
            setTotalBackups(res.data.total || 0);
        } catch (err) {
            setError(err.response?.data?.detail || 'Ошибка загрузки списка копий');
            setBackups([]);
            setTotalBackups(0);
        }
        setIsLoading(false);
    };

    const handleApplyFilter = () => {
        if (page === 1) {
            fetchBackups();
        } else {
            setPage(1);
        }
    };

    const handleResetFilter = () => {
        setStartDate('');
        setEndDate('');
        if (page === 1) {
            setTimeout(() => setPage(p => p), 0); 
        } else {
            setPage(1);
        }
    };

    const handleCreateBackup = async () => {
        setActionLoading(true);
        setMessage('');
        setError('');
        try {
            const res = await api.post('/backups/create');
            setMessage(res.data.detail);
            fetchBackups();
        } catch (err) {
            setError(err.response?.data?.detail || 'Ошибка при создании копии');
        }
        setActionLoading(false);
    };

    const handleRestore = async (filename) => {
        if (!window.confirm(`ВНИМАНИЕ!\nТекущая база данных будет удалена и перезаписана данными из файла:\n${filename}\n\nВы уверены, что хотите продолжить?`)) {
            return;
        }
        setActionLoading(true);
        setMessage('');
        setError('');
        try {
            const res = await api.post(`/backups/restore/${filename}`);
            setMessage(res.data.detail);
            setTimeout(() => {
                alert('База данных успешно восстановлена. Пожалуйста, войдите в систему заново.');
                localStorage.removeItem('token');
                window.location.href = '/login';
            }, 2000);
        } catch (err) {
            setError(err.response?.data?.detail || 'Ошибка при восстановлении базы данных');
            setActionLoading(false);
        }
    };

    const handleDeleteBackup = async (filename) => {
        if (window.confirm(`Вы уверены, что хотите удалить резервную копию ${filename}?`)) {
            setActionLoading(true);
            setError('');
            try {
                await api.delete(`/backups/${filename}`);
                setMessage(`Копия ${filename} успешно удалена`);
                fetchBackups();
            } catch (err) {
                setError(err.response?.data?.detail || 'Ошибка при удалении');
            }
            setActionLoading(false);
        }
    };

    if (!isAdmin) {
        return <Navigate to="/" replace />;
    }

    const thStyle = { padding: '12px', background: '#f8fafc', color: '#475569', textAlign: 'left', fontWeight: 'bold' };
    const tdStyle = { padding: '12px', borderBottom: '1px solid #e2e8f0', color: '#1e293b' };

    const formatBytes = (bytes) => {
        if (bytes === 0) return '0 Bytes';
        const k = 1024;
        const sizes = ['Bytes', 'KB', 'MB', 'GB'];
        const i = Math.floor(Math.log(bytes) / Math.log(k));
        return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + ' ' + sizes[i];
    };

    const totalPages = Math.ceil(totalBackups / limit) || 1;

    return (
        <div style={{ background: 'white', padding: '30px', borderRadius: '12px', boxShadow: '0 4px 6px -1px rgba(0,0,0,0.1)' }}>
            <h2 style={{ margin: '0 0 20px 0', color: '#0f172a' }}>Резервные копии БД</h2>
            
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px' }}>
                <p style={{ color: '#64748b', margin: 0, fontSize: '14px' }}>
                    Система автоматически создает копии каждые 6 часов. Доступ к этой странице есть только у администратора.
                </p>
                <button 
                    onClick={handleCreateBackup} 
                    disabled={actionLoading}
                    style={{ background: '#10b981', color: 'white', padding: '10px 20px', borderRadius: '6px', border: 'none', cursor: actionLoading ? 'not-allowed' : 'pointer', fontWeight: 'bold' }}
                >
                    {actionLoading ? 'Выполнение...' : 'Создать копию сейчас'}
                </button>
            </div>

            <div style={{ display: 'flex', gap: '15px', marginBottom: '20px', alignItems: 'flex-end', flexWrap: 'wrap' }}>
                <div style={{ display: 'flex', flexDirection: 'column', gap: '5px' }}>
                    <label style={{ fontSize: '12px', fontWeight: 'bold', color: '#475569' }}>С даты</label>
                    <input 
                        type="date" 
                        value={startDate} 
                        min={minDateStr}
                        max={maxDateStr}
                        onChange={e => setStartDate(e.target.value)} 
                        style={{ padding: '8px', borderRadius: '6px', border: '1px solid #cbd5e1' }}
                    />
                </div>
                <div style={{ display: 'flex', flexDirection: 'column', gap: '5px' }}>
                    <label style={{ fontSize: '12px', fontWeight: 'bold', color: '#475569' }}>По дату</label>
                    <input 
                        type="date" 
                        value={endDate} 
                        min={minDateStr}
                        max={maxDateStr}
                        onChange={e => setEndDate(e.target.value)} 
                        style={{ padding: '8px', borderRadius: '6px', border: '1px solid #cbd5e1' }}
                    />
                </div>
                <button onClick={handleApplyFilter} style={{ background: '#3b82f6', color: 'white', padding: '9px 16px', borderRadius: '6px', border: 'none', cursor: 'pointer', fontWeight: 'bold', height: '35px' }}>
                    Применить
                </button>
                <button onClick={handleResetFilter} style={{ background: '#e2e8f0', color: '#475569', padding: '9px 16px', borderRadius: '6px', border: 'none', cursor: 'pointer', fontWeight: 'bold', height: '35px' }}>
                    Сбросить
                </button>
            </div>

            {error && <div style={{ background: '#fee2e2', color: '#dc2626', padding: '12px', borderRadius: '6px', marginBottom: '20px', fontWeight: 'bold' }}>{error}</div>}
            {message && <div style={{ background: '#d1fae5', color: '#059669', padding: '12px', borderRadius: '6px', marginBottom: '20px', fontWeight: 'bold' }}>{message}</div>}

            <table style={{ width: '100%', borderCollapse: 'collapse' }}>
                <thead>
                    <tr>
                        <th style={thStyle}>Имя файла</th>
                        <th style={thStyle}>Дата создания (UTC)</th>
                        <th style={thStyle}>Размер</th>
                        <th style={{...thStyle, textAlign: 'right'}}>Действия</th>
                    </tr>
                </thead>
                <tbody>
                    {isLoading ? (
                        <tr><td colSpan="4" style={{ textAlign: 'center', padding: '20px' }}>Загрузка...</td></tr>
                    ) : backups.length === 0 ? (
                        <tr><td colSpan="4" style={{ textAlign: 'center', padding: '20px', color: '#64748b' }}>Резервные копии не найдены</td></tr>
                    ) : (
                        backups.map(b => (
                            <tr key={b.filename}>
                                <td style={tdStyle}><strong>{b.filename}</strong></td>
                                <td style={tdStyle}>{new Date(b.created_at).toLocaleString('ru-RU')}</td>
                                <td style={tdStyle}>{formatBytes(b.size)}</td>
                                <td style={{...tdStyle, textAlign: 'right'}}>
                                    <button 
                                        onClick={() => handleRestore(b.filename)}
                                        disabled={actionLoading}
                                        style={{ background: '#ef4444', color: 'white', border: 'none', padding: '8px 16px', borderRadius: '4px', cursor: actionLoading ? 'not-allowed' : 'pointer', fontWeight: 'bold', marginRight: '8px' }}
                                    >
                                        Восстановить
                                    </button>
                                    <button 
                                        onClick={() => handleDeleteBackup(b.filename)}
                                        disabled={actionLoading}
                                        style={{ background: '#fef2f2', color: '#dc2626', border: 'none', padding: '8px 16px', borderRadius: '4px', cursor: actionLoading ? 'not-allowed' : 'pointer', fontWeight: 'bold' }}
                                    >
                                        Удалить
                                    </button>
                                </td>
                            </tr>
                        ))
                    )}
                </tbody>
            </table>

            <div style={{ marginTop: '20px', display: 'flex', justifyContent: 'center', gap: '15px', alignItems: 'center' }}>
                <button 
                    disabled={page === 1 || isLoading} 
                    onClick={() => setPage(p => p - 1)} 
                    style={{ padding: '8px 16px', borderRadius: '6px', border: '1px solid #cbd5e1', cursor: page === 1 ? 'not-allowed' : 'pointer', background: page === 1 ? '#f8fafc' : 'white' }}
                >
                    Назад
                </button>
                <span style={{ padding: '8px', fontWeight: 'bold', color: '#475569' }}>
                    Страница {page} из {totalPages} (Всего: {totalBackups})
                </span>
                <button 
                    disabled={page >= totalPages || isLoading} 
                    onClick={() => setPage(p => p + 1)} 
                    style={{ padding: '8px 16px', borderRadius: '6px', border: '1px solid #cbd5e1', cursor: page >= totalPages ? 'not-allowed' : 'pointer', background: page >= totalPages ? '#f8fafc' : 'white' }}
                >
                    Вперед
                </button>
            </div>
        </div>
    );
}
