import { useState, useEffect, useMemo } from 'react';
import { useOutletContext } from 'react-router-dom';
import api from '../api/axios';
import { PieChart, Pie, Cell, Tooltip as RechartsTooltip, BarChart, Bar, XAxis, YAxis, CartesianGrid, ResponsiveContainer, Legend } from 'recharts';

export default function ResponseLogs() {
    const { currentUser } = useOutletContext();
    const canEdit = currentUser.role === 'admin' || currentUser.role === 'security';

    const getNovosibirskDateString = () => {
        const d = new Date(new Date().toLocaleString("en-US", {timeZone: "Asia/Novosibirsk"}));
        return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
    };
    const minDateStr = "2000-01-01";
    const maxDateStr = getNovosibirskDateString();

    const [logs, setLogs] = useState([]);
    const [allLogsStats, setAllLogsStats] = useState([]);
    const [staffMap, setStaffMap] = useState({});
    const [measMap, setMeasMap] = useState({});
    const [incMap, setIncMap] = useState({});
    const [incDetailsMap, setIncDetailsMap] = useState({}); 
    
    const [availableIncs, setAvailableIncs] = useState([]);
    const [availableMeas, setAvailableMeas] = useState([]);
    const [filterInc, setFilterInc] = useState('');
    const [filterMeas, setFilterMeas] = useState('');
    
    const [sortOrder, setSortOrder] = useState('asc');
    const [startDate, setStartDate] = useState('');
    const [endDate, setEndDate] = useState('');

    const [page, setPage] = useState(1);
    const [limit] = useState(5);
    const [isModalOpen, setIsModalOpen] = useState(false);
    const [detailsLog, setDetailsLog] = useState(null);
    const [editingId, setEditingId] = useState(null);
    const [modalError, setModalError] = useState('');
    const [isLoading, setIsLoading] = useState(false);
    const [formData, setFormData] = useState({ id_inc: 1, id_meas: 1, id_s: 1, date_exec: getNovosibirskDateString(), time_exec: '12:00', result: '' });

    const COLORS = ['#8b5cf6', '#3b82f6', '#10b981', '#f59e0b', '#ef4444', '#64748b', '#06b6d4', '#ec4899'];

    useEffect(() => { fetchLookups(); fetchLogs(); }, [page, filterInc, filterMeas, sortOrder, startDate, endDate]);

    const fetchLookups = async () => {
        try {
            const [staffRes, measRes, incRes] = await Promise.all([
                api.get('/staff/?skip=0&limit=1000'),
                api.get('/response_measures/?skip=0&limit=1000'),
                api.get('/incidents/?skip=0&limit=1000')
            ]);
            const sMap = {};
            if (Array.isArray(staffRes.data)) staffRes.data.forEach(s => sMap[s.id_s] = `${s.surname} ${s.name[0]}.`);
            setStaffMap(sMap);
            const mMap = {};
            if (Array.isArray(measRes.data)) measRes.data.forEach(m => mMap[m.id_meas] = m.meas_name);
            setMeasMap(mMap);
            const iMap = {}; const iDetails = {};
            if (Array.isArray(incRes.data)) incRes.data.forEach(i => { iMap[i.id_inc] = i.inc_type; iDetails[i.id_inc] = i; });
            setIncMap(iMap); setIncDetailsMap(iDetails);
        } catch (err) {}
    };

    const fetchLogs = async () => {
        setIsLoading(true);
        try {
            const allRes = await api.get('/response_logs/?skip=0&limit=1000');
            if (Array.isArray(allRes.data)) {
                setAllLogsStats(allRes.data);
                setAvailableIncs([...new Set(allRes.data.map(l => l.id_inc))].sort((a, b) => a - b));
                setAvailableMeas([...new Set(allRes.data.map(l => l.id_meas))].sort((a, b) => a - b));
            }
            
            let url = `/response_logs/?skip=${(page - 1) * limit}&limit=${limit}&sort_order=${sortOrder}`;
            if (startDate) url += `&start_date=${startDate}`;
            if (endDate) url += `&end_date=${endDate}`;
            const res = await api.get(url);
            
            let data = Array.isArray(res.data) ? res.data : [];
            if (filterInc) data = data.filter(l => l.id_inc.toString() === filterInc.toString());
            if (filterMeas) data = data.filter(l => l.id_meas.toString() === filterMeas.toString());
            setLogs(data);
        } catch (err) { setLogs([]); }
        setIsLoading(false);
    };

    const handleReset = () => {
        setSortOrder('asc');
        setStartDate('');
        setEndDate('');
        setFilterInc('');
        setFilterMeas('');
        setPage(1);
    };

    const handleSubmit = async (e) => {
        e.preventDefault();
        setModalError('');
        
        // Валидация существования меры и сотрудника
        try {
            await api.get(`/response_measures/${formData.id_meas}`);
        } catch (err) {
            return setModalError('Ошибка: Меры реагирования с таким ID не существует.');
        }

        try {
            await api.get(`/staff/${formData.id_s}`);
        } catch (err) {
            return setModalError('Ошибка: Сотрудника с таким ID не существует.');
        }

        let selectedTime = formData.time_exec;
        if (selectedTime && selectedTime.length === 5) selectedTime += ':00';
        
        const selectedDateTime = new Date(`${formData.date_exec}T${selectedTime}`);
        if (selectedDateTime > new Date()) return setModalError('Ошибка: Нельзя указывать дату/время реагирования из будущего.');

        const relatedInc = incDetailsMap[formData.id_inc];
        if (relatedInc) {
            const closedStates = ['закрыт', 'closed', 'resolved', 'done', 'отработан'];
            if (!editingId && closedStates.includes(relatedInc.state.toLowerCase())) return setModalError('Ошибка: инцидент уже закрыт.');
            const incDateTime = new Date(`${relatedInc.inc_date}T${relatedInc.inc_time}`);
            if (selectedDateTime < incDateTime) return setModalError('Ошибка: Время реагирования не может быть раньше регистрации инцидента.');
        }
        
        let payload = { ...formData, time_exec: selectedTime };
        try {
            if (editingId) await api.put(`/response_logs/${editingId}`, payload);
            else await api.post('/response_logs/', payload);
            setIsModalOpen(false); fetchLogs(); fetchLookups(); 
        } catch (err) { setModalError(err.response?.data?.detail || 'Ошибка при сохранении.'); }
    };

    const handleDelete = async (id_log) => {
        if (window.confirm('Удалить?')) { await api.delete(`/response_logs/${id_log}`); fetchLogs(); }
    };

    const openModal = (log = null) => {
        setModalError('');
        if (log) { setFormData({...log, time_exec: log.time_exec ? log.time_exec.slice(0, 5) : '', result: log.result || ''}); setEditingId(log.id_log); } 
        else { setFormData({ id_inc: availableIncs.length ? availableIncs[0] : 1, id_meas: 1, id_s: currentUser.id_s, date_exec: getNovosibirskDateString(), time_exec: '12:00', result: '' }); setEditingId(null); }
        setIsModalOpen(true);
    };

    const measData = useMemo(() => {
        const counts = allLogsStats.reduce((acc, l) => {
            const mName = measMap[l.id_meas] || `Мера ${l.id_meas}`;
            acc[mName] = (acc[mName]||0)+1; return acc;
        }, {});
        return Object.keys(counts).map(k => ({ name: k, value: counts[k] }));
    }, [allLogsStats, measMap]);

    const staffData = useMemo(() => {
        if (currentUser.role !== 'admin') {
            const myIncidents = Object.keys(incDetailsMap).length;
            const totalStaff = Object.keys(staffMap).length || 1;
            const avg = (myIncidents / totalStaff).toFixed(1);

            return [
                { name: 'Мои инциденты', количество: myIncidents },
                { name: 'В среднем на сотр.', количество: parseFloat(avg) }
            ];
        }

        const counts = allLogsStats.reduce((acc, l) => {
            const sName = staffMap[l.id_s] || `ID ${l.id_s}`;
            acc[sName] = (acc[sName]||0)+1; return acc;
        }, {});
        return Object.keys(counts).map(k => ({ name: k, количество: counts[k] }));
    }, [allLogsStats, staffMap, incDetailsMap, currentUser.role]);

    const calcHours = (log, inc) => {
        if(!inc) return 0;
        const d1 = new Date(`${inc.inc_date}T${inc.inc_time}`);
        const d2 = new Date(`${log.date_exec}T${log.time_exec}`);
        let diff = (d2 - d1) / (1000 * 60 * 60);
        return diff > 0 ? diff : 0;
    };
    
    let totalHours = 0, validLogs = 0;
    allLogsStats.forEach(l => {
        const inc = incDetailsMap[l.id_inc];
        if (inc) { totalHours += calcHours(l, inc); validLogs++; }
    });
    const avgHours = validLogs ? (totalHours / validLogs).toFixed(1) : 0;
    const currentHours = detailsLog ? calcHours(detailsLog, incDetailsMap[detailsLog.id_inc]).toFixed(1) : 0;
    
    const modalHoursData = detailsLog ? [
        { name: 'Этот случай', количество: parseFloat(currentHours) },
        { name: 'В среднем', количество: parseFloat(avgHours) }
    ] : [];

    const labelStyle = { fontSize: '12px', fontWeight: 'bold', color: '#475569', marginBottom: '-5px' };
    const tdStyle = { padding: '12px', wordBreak: 'break-word', maxWidth: '200px' };
    const todayDate = getNovosibirskDateString();

    const renderPieLegend = (props) => {
        const { payload } = props;
        return (
            <ul style={{ listStyle: 'none', margin: 0, padding: 0, maxHeight: '200px', overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: '8px', fontSize: '12px' }}>
                {payload.map((entry, index) => (
                    <li key={`item-${index}`} style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                        <span style={{ width: '12px', height: '12px', backgroundColor: entry.color, borderRadius: '2px', flexShrink: 0 }} />
                        <span style={{ color: '#475569', lineHeight: '1.2' }}>{entry.value}</span>
                    </li>
                ))}
            </ul>
        );
    };

    const renderBarLegend = (data, customColors) => (
        <ul style={{ listStyle: 'none', margin: '15px 0 0 0', padding: 0, maxHeight: '80px', overflowY: 'auto', display: 'flex', flexWrap: 'wrap', justifyContent: 'center', gap: '12px', fontSize: '12px' }}>
            {data.map((entry, index) => (
                <li key={`item-${index}`} style={{ display: 'flex', alignItems: 'center', gap: '5px' }}>
                    <span style={{ width: '12px', height: '12px', backgroundColor: customColors[index % customColors.length], borderRadius: '2px', flexShrink: 0 }} />
                    <span style={{ color: '#475569', lineHeight: '1.2' }}>{entry.name}</span>
                </li>
            ))}
        </ul>
    );

    return (
        <div style={{ background: 'white', padding: '30px', borderRadius: '12px', boxShadow: '0 4px 6px -1px rgba(0,0,0,0.1)' }}>
            <style>{`@keyframes spin { 0% { transform: rotate(0deg); } 100% { transform: rotate(360deg); } }`}</style>
            
            <div style={{ display: 'flex', gap: '20px', marginBottom: '30px', height: '320px' }}>
                <div style={{ flex: 1, background: '#f8fafc', borderRadius: '10px', padding: '15px', display: 'flex', flexDirection: 'column' }}>
                    <h4 style={{ margin: '0 0 10px 0', textAlign: 'center', color: '#475569' }}>Частота использования мер</h4>
                    <div style={{ flex: 1, position: 'relative' }}>
                        <ResponsiveContainer width="100%" height="100%">
                            <PieChart>
                                <Pie data={measData} cx="45%" cy="50%" outerRadius={80} dataKey="value" stroke="none">
                                    {measData.map((e, i) => <Cell key={`cell-${i}`} fill={COLORS[i % COLORS.length]} />)}
                                </Pie>
                                <RechartsTooltip />
                                <Legend layout="vertical" verticalAlign="middle" align="right" wrapperStyle={{ width: '35%', paddingLeft: '10px' }} content={renderPieLegend} />
                            </PieChart>
                        </ResponsiveContainer>
                    </div>
                </div>
                <div style={{ flex: 1, background: '#f8fafc', borderRadius: '10px', padding: '15px', display: 'flex', flexDirection: 'column' }}>
                    <h4 style={{ margin: '0 0 10px 0', textAlign: 'center', color: '#475569' }}>
                        {currentUser.role === 'admin' ? 'Реагирования по сотрудникам' : 'Статистика инцидентов'}
                    </h4>
                    <div style={{ flex: 1 }}>
                        <ResponsiveContainer width="100%" height="100%">
                            <BarChart data={staffData} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                                <CartesianGrid strokeDasharray="3 3" />
                                <XAxis dataKey="name" tick={false} axisLine={true} />
                                <YAxis allowDecimals={false} />
                                <RechartsTooltip />
                                <Legend content={() => renderBarLegend(staffData, COLORS)} verticalAlign="bottom" />
                                <Bar dataKey="количество" radius={[4, 4, 0, 0]}>
                                    {staffData.map((entry, index) => (
                                        <Cell key={`cell-${index}`} fill={COLORS[index % COLORS.length]} />
                                    ))}
                                </Bar>
                            </BarChart>
                        </ResponsiveContainer>
                    </div>
                </div>
            </div>

            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px', flexWrap: 'wrap', gap: '10px' }}>
                <h2 style={{ margin: 0, color: '#0f172a' }}>Журнал реагирования</h2>
                <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
                    <select value={sortOrder} onChange={e => setSortOrder(e.target.value)} style={{ padding: '8px', borderRadius: '6px', border: '1px solid #cbd5e1', cursor: 'pointer' }}>
                        <option value="asc">ID ↑</option>
                        <option value="desc">ID ↓</option>
                    </select>
                    <input type="date" value={startDate} min={minDateStr} max={maxDateStr} onChange={e => setStartDate(e.target.value)} style={{ padding: '8px', borderRadius: '6px', border: '1px solid #cbd5e1' }} title="С даты"/>
                    <input type="date" value={endDate} min={minDateStr} max={maxDateStr} onChange={e => setEndDate(e.target.value)} style={{ padding: '8px', borderRadius: '6px', border: '1px solid #cbd5e1' }} title="По дату"/>
                    <select value={filterInc} onChange={e => setFilterInc(e.target.value)} style={{ padding: '8px', borderRadius: '6px', border: '1px solid #cbd5e1', cursor: 'pointer' }}>
                        <option value="">Все инциденты</option>
                        {availableIncs.map(i => <option key={i} value={i}>{i} ({incMap[i] || '...'})</option>)}
                    </select>
                    <select value={filterMeas} onChange={e => setFilterMeas(e.target.value)} style={{ padding: '8px', borderRadius: '6px', border: '1px solid #cbd5e1', cursor: 'pointer' }}>
                        <option value="">Все меры</option>
                        {availableMeas.map(m => <option key={m} value={m}>{m} ({measMap[m] || '...'})</option>)}
                    </select>
                    <button onClick={handleReset} style={{ background: '#e2e8f0', color: '#475569', padding: '8px 16px', borderRadius: '6px', border: 'none', cursor: 'pointer', fontWeight: 'bold' }}>Сброс</button>
                    {canEdit && <button onClick={() => openModal()} style={{ background: '#10b981', color: 'white', padding: '8px 16px', borderRadius: '6px', border: 'none', cursor: 'pointer', fontWeight: 'bold' }}>+ Добавить</button>}
                </div>
            </div>
            <table style={{ width: '100%', borderCollapse: 'collapse' }}>
                <thead><tr style={{ background: '#f8fafc', color: '#475569', textAlign: 'left' }}>
                    <th style={tdStyle}>ID</th><th style={tdStyle}>Инцидент</th><th style={tdStyle}>Мера</th><th style={tdStyle}>Дата/Время</th><th style={{...tdStyle, textAlign: 'right'}}>Действия</th>
                </tr></thead>
                <tbody>
                    {isLoading ? <tr><td colSpan="5" style={{ textAlign: 'center', padding: '40px' }}><div style={{ display: 'inline-block', width: '30px', height: '30px', border: '3px solid #e2e8f0', borderTopColor: '#3b82f6', borderRadius: '50%', animation: 'spin 1s linear infinite' }} /></td></tr> : logs.map(l => (
                        <tr key={l.id_log} style={{ borderBottom: '1px solid #e2e8f0' }}>
                            <td style={tdStyle}>{l.id_log}</td>
                            <td style={tdStyle}>{l.id_inc} <span style={{color: '#64748b'}}>({incMap[l.id_inc] || '...'})</span></td>
                            <td style={tdStyle}>{l.id_meas} <span style={{color: '#64748b'}}>({measMap[l.id_meas] || '...'})</span></td>
                            <td style={tdStyle}>{l.date_exec} {l.time_exec}</td>
                            <td style={{...tdStyle, textAlign: 'right'}}>
                                <div style={{ display: 'flex', gap: '8px', justifyContent: 'flex-end', flexWrap: 'wrap' }}>
                                    <button onClick={() => setDetailsLog(l)} style={{ background: '#f1f5f9', color: '#475569', border: 'none', padding: '6px 12px', borderRadius: '4px', cursor: 'pointer', fontWeight: 'bold' }}>Инфо</button>
                                    {canEdit && <>
                                        <button onClick={() => openModal(l)} style={{ background: '#eff6ff', color: '#2563eb', border: 'none', padding: '6px 12px', borderRadius: '4px', cursor: 'pointer', fontWeight: 'bold' }}>Изм.</button>
                                        <button onClick={() => handleDelete(l.id_log)} style={{ background: '#fef2f2', color: '#dc2626', border: 'none', padding: '6px 12px', borderRadius: '4px', cursor: 'pointer', fontWeight: 'bold' }}>Удалить</button>
                                    </>}
                                </div>
                            </td>
                        </tr>
                    ))}
                </tbody>
            </table>
            
            <div style={{ marginTop: '20px', display: 'flex', justifyContent: 'center', gap: '15px' }}>
                <button disabled={page === 1 || isLoading} onClick={() => setPage(p => p - 1)} style={{ padding: '8px 16px', borderRadius: '6px', border: '1px solid #cbd5e1', cursor: 'pointer' }}>Назад</button>
                <span style={{ padding: '8px', fontWeight: 'bold', color: '#475569' }}>Страница {page}</span>
                <button disabled={logs.length < limit || isLoading} onClick={() => setPage(p => p + 1)} style={{ padding: '8px 16px', borderRadius: '6px', border: '1px solid #cbd5e1', cursor: 'pointer' }}>Вперед</button>
            </div>

            {detailsLog && (
                <div style={{ position: 'fixed', top: 0, left: 0, right: 0, bottom: 0, background: 'rgba(0,0,0,0.5)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1000 }}>
                    <div style={{ background: 'white', padding: '30px', borderRadius: '12px', width: '450px', maxHeight: '90vh', overflowY: 'auto' }}>
                        <h3 style={{ marginTop: 0, marginBottom: '20px' }}>Реагирование #{detailsLog.id_log}</h3>
                        <div style={{ display: 'flex', flexDirection: 'column', gap: '10px', fontSize: '14px' }}>
                            <div><strong>Инцидент:</strong> {detailsLog.id_inc} ({incMap[detailsLog.id_inc] || '...'})</div>
                            <div><strong>Мера:</strong> {detailsLog.id_meas} ({measMap[detailsLog.id_meas] || '...'})</div>
                            <div><strong>Ответственный:</strong> {detailsLog.id_s} ({staffMap[detailsLog.id_s] || '...'})</div>
                            <div><strong>Результат:</strong><div style={{ background: '#f8fafc', padding: '10px', borderRadius: '6px', marginTop: '5px', wordBreak: 'break-word' }}>{detailsLog.result || 'Нет данных'}</div></div>
                        </div>
                        <div style={{ marginTop: '20px', height: '300px', paddingBottom: '20px' }}>
                            <h5 style={{ margin: '0 0 10px 0', color: '#475569' }}>Скорость реакции (Часы)</h5>
                            <ResponsiveContainer width="100%" height="100%">
                                <BarChart data={modalHoursData} layout="vertical" margin={{ top: 0, right: 10, left: -10, bottom: 40 }}>
                                    <CartesianGrid strokeDasharray="3 3" />
                                    <XAxis type="number" allowDecimals={false} />
                                    <YAxis dataKey="name" type="category" tick={false} width={20} />
                                    <RechartsTooltip />
                                    <Legend content={() => renderBarLegend(modalHoursData, ['#8b5cf6', '#10b981'])} verticalAlign="bottom" />
                                    <Bar dataKey="количество" barSize={20} radius={[0, 4, 4, 0]}>
                                        <Cell fill="#8b5cf6" />
                                        <Cell fill="#10b981" />
                                    </Bar>
                                </BarChart>
                            </ResponsiveContainer>
                        </div>
                        <button onClick={() => setDetailsLog(null)} style={{ width: '100%', marginTop: '20px', background: '#e2e8f0', color: '#475569', padding: '10px', border: 'none', borderRadius: '6px', cursor: 'pointer', fontWeight: 'bold' }}>Закрыть</button>
                    </div>
                </div>
            )}

            {isModalOpen && (
                <div style={{ position: 'fixed', top: 0, left: 0, right: 0, bottom: 0, background: 'rgba(0,0,0,0.5)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1000 }}>
                    <div style={{ background: 'white', padding: '30px', borderRadius: '12px', width: '450px' }}>
                        <h3 style={{ marginTop: 0 }}>{editingId ? 'Редактировать' : 'Новая запись'}</h3>
                        {modalError && <div style={{ padding: '10px', marginBottom: '15px', background: '#fee2e2', color: '#991b1b', borderRadius: '6px' }}>{modalError}</div>}
                        <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
                            <div style={{ display: 'flex', gap: '10px' }}>
                                <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: '12px' }}><label style={labelStyle}>ID Инцидента</label><input type="number" min="1" value={formData.id_inc} onChange={e => setFormData({...formData, id_inc: parseInt(e.target.value) || 1})} required style={{ padding: '8px', border: '1px solid #cbd5e1', borderRadius: '6px' }} disabled={!!editingId}/></div>
                                <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: '12px' }}><label style={labelStyle}>ID Меры</label><input type="number" min="1" value={formData.id_meas} onChange={e => setFormData({...formData, id_meas: parseInt(e.target.value) || 1})} required style={{ padding: '8px', border: '1px solid #cbd5e1', borderRadius: '6px' }}/></div>
                            </div>
                            <label style={labelStyle}>ID Сотрудника (авто)</label>
                            <input type="number" value={formData.id_s} onChange={e => setFormData({...formData, id_s: parseInt(e.target.value) || 1})} disabled={currentUser.role !== 'admin'} required style={{ padding: '8px', border: '1px solid #cbd5e1', borderRadius: '6px', background: currentUser.role !== 'admin' ? '#f1f5f9' : 'white' }}/>
                            <div style={{ display: 'flex', gap: '10px' }}>
                                <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: '12px' }}><label style={labelStyle}>Дата</label><input type="date" min={minDateStr} max={todayDate} value={formData.date_exec} onChange={e => setFormData({...formData, date_exec: e.target.value})} required style={{ padding: '8px', border: '1px solid #cbd5e1', borderRadius: '6px' }}/></div>
                                <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: '12px' }}><label style={labelStyle}>Время</label><input type="time" step="1" value={formData.time_exec} onChange={e => setFormData({...formData, time_exec: e.target.value})} required style={{ padding: '8px', border: '1px solid #cbd5e1', borderRadius: '6px' }}/></div>
                            </div>
                            <label style={labelStyle}>Результат</label><textarea value={formData.result} onChange={e => setFormData({...formData, result: e.target.value})} rows="2" style={{ padding: '8px', border: '1px solid #cbd5e1', borderRadius: '6px', resize: 'none' }}></textarea>
                            <div style={{ display: 'flex', gap: '10px', marginTop: '5px' }}>
                                <button type="submit" style={{ flex: 1, background: '#3b82f6', color: 'white', padding: '10px', border: 'none', borderRadius: '6px', cursor: 'pointer' }}>Сохранить</button>
                                <button type="button" onClick={() => setIsModalOpen(false)} style={{ flex: 1, background: '#e2e8f0', color: '#475569', padding: '10px', border: 'none', borderRadius: '6px', cursor: 'pointer' }}>Отмена</button>
                            </div>
                        </form>
                    </div>
                </div>
            )}
        </div>
    );
}
