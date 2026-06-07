import { useState, useEffect, useMemo } from 'react';
import { useOutletContext } from 'react-router-dom';
import api from '../api/axios';
import { PieChart, Pie, Cell, Tooltip as RechartsTooltip, BarChart, Bar, XAxis, YAxis, CartesianGrid, ResponsiveContainer, Legend } from 'recharts';

export default function Objects() {
    const { currentUser } = useOutletContext();
    const canEdit = currentUser.role === 'admin'; 

    const [objects, setObjects] = useState([]);
    const [allObjectsStats, setAllObjectsStats] = useState([]);
    const [allIncidents, setAllIncidents] = useState([]);
    const [availableTypes, setAvailableTypes] = useState([]); 
    
    // Новое состояние для сортировки
    const [sortOrder, setSortOrder] = useState('asc');
    
    const [page, setPage] = useState(1);
    const [limit] = useState(5);
    const [filterType, setFilterType] = useState('');
    const [isModalOpen, setIsModalOpen] = useState(false);
    const [detailsObj, setDetailsObj] = useState(null);
    const [editingId, setEditingId] = useState(null);
    const [isLoading, setIsLoading] = useState(false);
    const [formData, setFormData] = useState({ obj_name: '', obj_type: '', location: '' });

    const COLORS = ['#3b82f6', '#10b981', '#f59e0b', '#8b5cf6', '#ef4444', '#64748b', '#06b6d4', '#ec4899'];

    useEffect(() => { fetchLookups(); }, []);
    // Добавлен sortOrder в зависимости
    useEffect(() => { fetchObjects(); }, [page, filterType, sortOrder]);

    const fetchLookups = async () => {
        try {
            const incRes = await api.get('/incidents/?skip=0&limit=1000');
            if (Array.isArray(incRes.data)) setAllIncidents(incRes.data);
        } catch (err) {}
    };

    const fetchObjects = async () => {
        setIsLoading(true);
        try {
            const allRes = await api.get('/objects/?skip=0&limit=1000');
            if (Array.isArray(allRes.data)) {
                setAllObjectsStats(allRes.data);
                setAvailableTypes([...new Set(allRes.data.map(o => o.obj_type))]);
            }
            // Запрос с учетом серверной сортировки
            const res = await api.get(`/objects/?skip=${(page - 1) * limit}&limit=${limit}&sort_order=${sortOrder}`);
            let data = Array.isArray(res.data) ? res.data : [];
            if (filterType) data = data.filter(o => o.obj_type === filterType);
            setObjects(data);
        } catch (err) { setObjects([]); }
        setIsLoading(false);
    };

    // Функция сброса
    const handleReset = () => {
        setSortOrder('asc');
        setFilterType('');
        setPage(1);
    };

    const handleSubmit = async (e) => {
        e.preventDefault();
        if (editingId) await api.put(`/objects/${editingId}`, formData);
        else await api.post('/objects/', formData);
        setIsModalOpen(false); fetchObjects(); 
    };

    const handleDelete = async (id_obj) => {
        if (window.confirm('Удалить?')) { await api.delete(`/objects/${id_obj}`); fetchObjects(); }
    };

    const openModal = (obj = null) => {
        if (obj) { setFormData({ obj_name: obj.obj_name, obj_type: obj.obj_type, location: obj.location || '' }); setEditingId(obj.id_obj); } 
        else { setFormData({ obj_name: '', obj_type: 'Сервер', location: '' }); setEditingId(null); }
        setIsModalOpen(true);
    };

    const typeData = useMemo(() => {
        const counts = allObjectsStats.reduce((acc, o) => { acc[o.obj_type] = (acc[o.obj_type]||0)+1; return acc; }, {});
        return Object.keys(counts).map(k => ({ name: k, value: counts[k] }));
    }, [allObjectsStats]);

    const typeColorsMap = useMemo(() => {
        const map = {};
        typeData.forEach((item, index) => {
            map[item.name] = COLORS[index % COLORS.length];
        });
        return map;
    }, [typeData]);

    const incData = useMemo(() => {
        const counts = allIncidents.reduce((acc, i) => { acc[i.id_obj] = (acc[i.id_obj]||0)+1; return acc; }, {});
        return Object.keys(counts).map(k => {
            const obj = allObjectsStats.find(o => o.id_obj.toString() === k);
            return { name: obj ? obj.obj_name : `ID ${k}`, количество: counts[k] };
        }).sort((a, b) => b.количество - a.количество).slice(0, 5);
    }, [allIncidents, allObjectsStats]);

    const avgIncidents = allObjectsStats.length > 0 ? (allIncidents.length / allObjectsStats.length).toFixed(1) : 0;
    const currentObjIncidents = detailsObj ? allIncidents.filter(i => i.id_obj === detailsObj.id_obj).length : 0;
    
    const modalIncData = detailsObj ? [
        { name: 'Этот объект', количество: currentObjIncidents },
        { name: 'В среднем', количество: parseFloat(avgIncidents) }
    ] : [];

    const labelStyle = { fontSize: '12px', fontWeight: 'bold', color: '#475569', marginBottom: '-5px' };
    const tdStyle = { padding: '12px', wordBreak: 'break-word', maxWidth: '200px' };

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
                    <h4 style={{ margin: '0 0 10px 0', textAlign: 'center', color: '#475569' }}>Объекты по типам</h4>
                    <div style={{ flex: 1, position: 'relative' }}>
                        <ResponsiveContainer width="100%" height="100%">
                            <PieChart>
                                <Pie data={typeData} cx="45%" cy="50%" outerRadius={80} dataKey="value" stroke="none">
                                    {typeData.map((e, i) => <Cell key={`cell-${i}`} fill={typeColorsMap[e.name] || '#ccc'} />)}
                                </Pie>
                                <RechartsTooltip />
                                <Legend layout="vertical" verticalAlign="middle" align="right" wrapperStyle={{ width: '35%', paddingLeft: '10px' }} content={renderPieLegend} />
                            </PieChart>
                        </ResponsiveContainer>
                    </div>
                </div>
                <div style={{ flex: 1, background: '#f8fafc', borderRadius: '10px', padding: '15px', display: 'flex', flexDirection: 'column' }}>
                    <h4 style={{ margin: '0 0 10px 0', textAlign: 'center', color: '#475569' }}>Топ 5 объектов по инцидентам</h4>
                    <div style={{ flex: 1 }}>
                        <ResponsiveContainer width="100%" height="100%">
                            <BarChart data={incData} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                                <CartesianGrid strokeDasharray="3 3" />
                                <XAxis dataKey="name" tick={false} axisLine={true} />
                                <YAxis allowDecimals={false} />
                                <RechartsTooltip />
                                <Legend content={() => renderBarLegend(incData, COLORS)} verticalAlign="bottom" />
                                <Bar dataKey="количество" radius={[4, 4, 0, 0]}>
                                    {incData.map((entry, index) => (
                                        <Cell key={`cell-${index}`} fill={COLORS[index % COLORS.length]} />
                                    ))}
                                </Bar>
                            </BarChart>
                        </ResponsiveContainer>
                    </div>
                </div>
            </div>

            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px', flexWrap: 'wrap', gap: '10px' }}>
                <h2 style={{ margin: 0, color: '#0f172a' }}>Реестр объектов</h2>
                <div style={{ display: 'flex', gap: '15px' }}>
                    <select value={sortOrder} onChange={e => setSortOrder(e.target.value)} style={{ padding: '8px', borderRadius: '6px', border: '1px solid #cbd5e1', cursor: 'pointer' }}>
                        <option value="asc">ID ↑</option>
                        <option value="desc">ID ↓</option>
                    </select>
                    <select value={filterType} onChange={e => setFilterType(e.target.value)} style={{ padding: '8px', borderRadius: '6px', border: '1px solid #cbd5e1', cursor: 'pointer' }}>
                        <option value="">Все типы</option>
                        {availableTypes.map(type => <option key={type} value={type}>{type}</option>)}
                    </select>
                    <button onClick={handleReset} style={{ background: '#e2e8f0', color: '#475569', padding: '8px 16px', borderRadius: '6px', border: 'none', cursor: 'pointer', fontWeight: 'bold' }}>Сброс</button>
                    {canEdit && <button onClick={() => openModal()} style={{ background: '#10b981', color: 'white', padding: '8px 16px', borderRadius: '6px', border: 'none', cursor: 'pointer' }}>+ Добавить</button>}
                </div>
            </div>
            <table style={{ width: '100%', borderCollapse: 'collapse' }}>
                <thead><tr style={{ background: '#f8fafc', color: '#475569', textAlign: 'left' }}>
                    <th style={tdStyle}>ID</th><th style={tdStyle}>Название</th><th style={tdStyle}>Тип</th><th style={tdStyle}>Локация</th><th style={{...tdStyle, textAlign: 'right'}}>Действия</th>
                </tr></thead>
                <tbody>
                    {isLoading ? <tr><td colSpan="5" style={{ textAlign: 'center', padding: '40px' }}><div style={{ display: 'inline-block', width: '30px', height: '30px', border: '3px solid #e2e8f0', borderTopColor: '#3b82f6', borderRadius: '50%', animation: 'spin 1s linear infinite' }} /></td></tr> : objects.map(obj => (
                        <tr key={obj.id_obj} style={{ borderBottom: '1px solid #e2e8f0' }}>
                            <td style={tdStyle}>{obj.id_obj}</td><td style={tdStyle}>{obj.obj_name}</td>
                            <td style={tdStyle}>
                                <span style={{ background: typeColorsMap[obj.obj_type] || '#cbd5e1', color: 'white', padding: '4px 8px', borderRadius: '12px', fontSize: '12px', fontWeight: 'bold' }}>
                                    {obj.obj_type}
                                </span>
                            </td>
                            <td style={tdStyle}>{obj.location}</td>
                            <td style={{...tdStyle, textAlign: 'right'}}>
                                <div style={{ display: 'flex', gap: '8px', justifyContent: 'flex-end', flexWrap: 'wrap' }}>
                                    <button onClick={() => setDetailsObj(obj)} style={{ background: '#f1f5f9', color: '#475569', border: 'none', padding: '6px 12px', borderRadius: '4px', cursor: 'pointer', fontWeight: 'bold' }}>Инфо</button>
                                    {canEdit && (
                                        <>
                                            <button onClick={() => openModal(obj)} style={{ background: '#eff6ff', color: '#2563eb', border: 'none', padding: '6px 12px', borderRadius: '4px', cursor: 'pointer', fontWeight: 'bold' }}>Изм.</button>
                                            <button onClick={() => handleDelete(obj.id_obj)} style={{ background: '#fef2f2', color: '#dc2626', border: 'none', padding: '6px 12px', borderRadius: '4px', cursor: 'pointer', fontWeight: 'bold' }}>Удалить</button>
                                        </>
                                    )}
                                </div>
                            </td>
                        </tr>
                    ))}
                </tbody>
            </table>
            
            <div style={{ marginTop: '20px', display: 'flex', justifyContent: 'center', gap: '15px' }}>
                <button disabled={page === 1 || isLoading} onClick={() => setPage(p => p - 1)} style={{ padding: '8px 16px', borderRadius: '6px', border: '1px solid #cbd5e1', cursor: 'pointer' }}>Назад</button>
                <span style={{ padding: '8px', fontWeight: 'bold', color: '#475569' }}>Страница {page}</span>
                <button disabled={objects.length < limit || isLoading} onClick={() => setPage(p => p + 1)} style={{ padding: '8px 16px', borderRadius: '6px', border: '1px solid #cbd5e1', cursor: 'pointer' }}>Вперед</button>
            </div>

            {detailsObj && (
                <div style={{ position: 'fixed', top: 0, left: 0, right: 0, bottom: 0, background: 'rgba(0,0,0,0.5)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1000 }}>
                    <div style={{ background: 'white', padding: '30px', borderRadius: '12px', width: '450px' }}>
                        <h3 style={{ marginTop: 0, marginBottom: '20px' }}>Объект: {detailsObj.obj_name}</h3>
                        <div style={{ display: 'flex', flexDirection: 'column', gap: '10px', fontSize: '14px', lineHeight: '1.5' }}>
                            <div><strong>ID:</strong> {detailsObj.id_obj}</div>
                            <div><strong>Тип:</strong> {detailsObj.obj_type}</div>
                            <div><strong>Локация:</strong> {detailsObj.location || '-'}</div>
                            <div><strong>Всего инцидентов здесь:</strong> {currentObjIncidents}</div>
                        </div>
                        <div style={{ marginTop: '20px', height: '300px', paddingBottom: '20px' }}>
                            <h5 style={{ margin: '0 0 10px 0', color: '#475569' }}>Сравнение инцидентов со средним</h5>
                            <ResponsiveContainer width="100%" height="100%">
                                <BarChart data={modalIncData} layout="vertical" margin={{ top: 0, right: 10, left: -10, bottom: 40 }}>
                                    <CartesianGrid strokeDasharray="3 3" />
                                    <XAxis type="number" allowDecimals={false} />
                                    <YAxis dataKey="name" type="category" tick={false} width={20} />
                                    <RechartsTooltip />
                                    <Legend content={() => renderBarLegend(modalIncData, ['#10b981', '#3b82f6'])} verticalAlign="bottom" />
                                    <Bar dataKey="количество" barSize={20} radius={[0, 4, 4, 0]}>
                                        <Cell fill="#10b981" />
                                        <Cell fill="#3b82f6" />
                                    </Bar>
                                </BarChart>
                            </ResponsiveContainer>
                        </div>
                        <button onClick={() => setDetailsObj(null)} style={{ width: '100%', marginTop: '20px', background: '#e2e8f0', color: '#475569', padding: '10px', border: 'none', borderRadius: '6px', cursor: 'pointer', fontWeight: 'bold' }}>Закрыть</button>
                    </div>
                </div>
            )}

            {isModalOpen && canEdit && (
                <div style={{ position: 'fixed', top: 0, left: 0, right: 0, bottom: 0, background: 'rgba(0,0,0,0.5)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1000 }}>
                    <div style={{ background: 'white', padding: '30px', borderRadius: '12px', width: '400px' }}>
                        <h3 style={{ marginTop: 0 }}>{editingId ? 'Редактировать' : 'Новый объект'}</h3>
                        <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
                            <label style={labelStyle}>Название</label><input maxLength="100" value={formData.obj_name} onChange={e => setFormData({...formData, obj_name: e.target.value})} required style={{ padding: '8px', border: '1px solid #cbd5e1', borderRadius: '6px' }}/>
                            <label style={labelStyle}>Тип</label><input maxLength="50" value={formData.obj_type} onChange={e => setFormData({...formData, obj_type: e.target.value})} required style={{ padding: '8px', border: '1px solid #cbd5e1', borderRadius: '6px' }}/>
                            <label style={labelStyle}>Локация</label><input maxLength="150" value={formData.location} onChange={e => setFormData({...formData, location: e.target.value})} style={{ padding: '8px', border: '1px solid #cbd5e1', borderRadius: '6px' }}/>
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
