import { BrowserRouter as Router, Routes, Route, Navigate } from 'react-router-dom';
import Login from './pages/Login';
import Register from './pages/Register';
import ForgotPassword from './pages/ForgotPassword';
import Incidents from './pages/Incidents';
import Vulnerabilities from './pages/Vulnerabilities';
import ResponseLogs from './pages/ResponseLogs';
import VulTypes from './pages/Vultype';
import ResponseMeasures from './pages/responsemeasures';
import Objects from './pages/Objects';
import Staff from './pages/Staff';
import Profile from './pages/Profile';
import SystemLogs from './pages/SystemLogs'; 
import Backups from './pages/Backups';
import ProtectedRoute from './components/ProtectedRoute';
import Layout from './components/Layout';
import Toast from './components/Toast';

function App() {
  return (
    <>
      <Toast />
      <Router>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="/register" element={<Register />} />
          <Route path="/forgot-password" element={<ForgotPassword />} />

          <Route element={
              <ProtectedRoute>
                  <Layout />
              </ProtectedRoute>
          }>
              <Route path="/incidents" element={<Incidents />} />
              <Route path="/vulnerabilities" element={<Vulnerabilities />} />
              <Route path="/response-logs" element={<ResponseLogs />} />
              <Route path="/objects" element={<Objects />} />
              <Route path="/staff" element={<Staff />} />
              <Route path="/profile" element={<Profile />} />
              <Route path="/vul-types" element={<VulTypes />} />
              <Route path="/response-measures" element={<ResponseMeasures />} />
              <Route path="/system-logs" element={<SystemLogs />} /> 
              <Route path="/backups" element={<Backups />} />
              
              <Route path="/" element={<Navigate to="/incidents" replace />} />
          </Route>
          
          <Route path="*" element={<h1 style={{textAlign: 'center', marginTop: '50px'}}>404 - Страница не найдена</h1>} />
        </Routes>
      </Router>
    </>
  );
}

export default App;
