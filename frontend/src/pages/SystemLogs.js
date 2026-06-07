import { useState, useEffect } from 'react';
import { useOutletContext, Navigate } from 'react-router-dom';
import api from '../api/axios';

export default function SystemLogs() {
    const { currentUser } = useOutletContext();
    
    const getNovosibirskDateString = () => {
        const d = new Date(new Date().toLocaleString("en-US", {timeZone: "Asia/Novosibirsk"}));
        return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
    };
    const minDateStr = "2000-01-01";
    const maxDateStr = getNovosibirskDateString();

    const [logs, setLogs] = useState([]);
    const [totalLogs, setTotalLogs] = useState(0);
    const [staffMap, setStaffMap] = useState({});
    
    const [startDate, setStartDate] = useState('');
    const [endDate, setEndDate] = useState('');
    
    const [page, setPage] = useState(1);
    const [limit] = useState(10);
    const [isLoading, setIsLoading] = useState(false);

    const isAdmin = currentUser.role === 'admin';

    const fetchStaff = async () => {
        if (!isAdmin) return;
        try {
            const res = await api.get('/staff/?skip=0&limit=1000');
            const map = {};
            if (Array.isArray(res.data)) {
                res.data.forEach(s => {
                    map[s.id_s] = `${s.surname} ${s.name[0]}. (${s.login})`;
                });
            }
            setStaffMap(map);
        } catch (err) {
            console.error(err);
        }
    };

    const fetchLogs = async () => {
        if (!isAdmin) return;
        setIsLoading(true);
        try {
            let url = `/system_logs/?skip=${(page - 1) * limit}&limit=${limit}`;
            if (startDate) url += `&start_date=${startDate}`;
            if (endDate) url += `&end_date=${endDate}`;

            const res = await api.get(url);
            setLogs(res.data.items || []);
            setTotalLogs(res.data.total || 0);
        } catch (err) {
            console.error(err);
            setLogs([]);
            setTotalLogs(0);
        }
        setIsLoading(false);
    };

    useEffect(() => {
        fetchStaff();
    }, []);

    useEffect(() => {
        fetchLogs();
    }, [page]);

    useEffect(() => {
        if (startDate === '' && endDate === '') {
             fetchLogs();
        }
    }, [startDate, endDate]);

    const handleApplyFilter = () => {
        if (page === 1) {
            fetchLogs();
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

    if (!isAdmin) {
        return <Navigate to="/" replace />;
    }

    const tdStyle = { padding: '12px', borderBottom: '1px solid #e2e8f0', color: '#1e293b' };
    const thStyle = { padding: '12px', background: '#f8fafc', color: '#475569', textAlign: 'left', fontWeight: 'bold' };

    const totalPages = Math.ceil(totalLogs / limit) || 1;

    return (
        <div style={{ background: 'white', padding: '30px', borderRadius: '12px', boxShadow: '0 4px 6px -1px rgba(0,0,0,0.1)' }}>
            <style>{`@keyframes spin { 0% { transform: rotate(0deg); } 100% { transform: rotate(360deg); } }`}</style>
            
            <h2 style={{ margin: '0 0 20px 0', color: '#0f172a' }}>Логи системы</h2>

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

            <table style={{ width: '100%', borderCollapse: 'collapse' }}>
                <thead>
                    <tr>
                        <th style={thStyle}>ID</th>
                        <th style={thStyle}>Пользователь</th>
                        <th style={thStyle}>Действие</th>
                        <th style={thStyle}>Дата и время</th>
                    </tr>
                </thead>
                <tbody>
                    {isLoading ? (
                        <tr>
                            <td colSpan="4" style={{ textAlign: 'center', padding: '40px' }}>
                                <div style={{ display: 'inline-block', width: '30px', height: '30px', border: '3px solid #e2e8f0', borderTopColor: '#3b82f6', borderRadius: '50%', animation: 'spin 1s linear infinite' }} />
                            </td>
                        </tr>
                    ) : logs.length === 0 ? (
                        <tr>
                            <td colSpan="4" style={{ textAlign: 'center', padding: '20px', color: '#64748b' }}>Записи не найдены</td>
                        </tr>
                    ) : (
                        logs.map(log => (
                            <tr key={log.id_log}>
                                <td style={tdStyle}>{log.id_log}</td>
                                <td style={tdStyle}>
                                    {log.id_s ? (staffMap[log.id_s] || `ID: ${log.id_s}`) : <span style={{ color: '#94a3b8' }}>Система / Неизвестно</span>}
                                </td>
                                <td style={tdStyle}>{log.action}</td>
                                <td style={tdStyle}>{new Date(log.timestamp).toLocaleString('ru-RU')}</td>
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
                    Страница {page} из {totalPages} (Всего: {totalLogs})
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
