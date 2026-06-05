from fastapi import FastAPI, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List
from fastapi.middleware.cors import CORSMiddleware
from datetime import timedelta, datetime, timezone, date, time
import logging
import smtplib
import re

import models
import schemas
from database import engine, get_db
from incident_utils import is_incident_overdue

from fastapi.security import OAuth2PasswordRequestForm
from auth import (
    get_password_hash, verify_password, create_access_token,
    get_current_user, ACCESS_TOKEN_EXPIRE_MINUTES, generate_2fa_code,
    send_2fa_email, TWO_FACTOR_CODE_EXPIRE_MINUTES
)

models.Base.metadata.create_all(bind=engine)

app = FastAPI(title="Security API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"], 
)

logger = logging.getLogger(__name__)

# Универсальные проверки доступа
def ensure_assignee_access(current_user: models.Staff, record_id_s: int):
    if current_user.role != "admin" and record_id_s != current_user.id_s:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Доступ запрещен. Вы не являетесь ответственным.")

def ensure_assignee_match(current_user: models.Staff, assignee_id: int):
    if current_user.role != "admin" and assignee_id != current_user.id_s:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Вы можете назначать ответственным только себя")

def ensure_not_future(d: date, t: time):
    if datetime.combine(d, t) > datetime.now():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Указаны дата или время из будущего")


@app.post("/objects/", response_model=schemas.ObjectResponse, status_code=status.HTTP_201_CREATED)
def create_object(obj: schemas.ObjectCreate, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    if current_user.role == "security":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Охрана не может добавлять объекты")
        
    db_obj = models.Object(**obj.model_dump())
    db.add(db_obj)
    db.commit()
    db.refresh(db_obj)
    return db_obj

@app.get("/objects/", response_model=List[schemas.ObjectResponse], status_code=status.HTTP_200_OK)
def read_objects(skip: int = 0, limit: int = 100, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    return db.query(models.Object).offset(skip).limit(limit).all()

@app.get("/objects/{obj_id}", response_model=schemas.ObjectResponse, status_code=status.HTTP_200_OK)
def read_object(obj_id: int, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    db_obj = db.query(models.Object).filter(models.Object.id_obj == obj_id).first()
    if not db_obj:
        raise HTTPException(status_code=404, detail="Object not found")
    return db_obj

@app.put("/objects/{obj_id}", response_model=schemas.ObjectResponse, status_code=status.HTTP_200_OK)
def update_object(obj_id: int, obj: schemas.ObjectCreate, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    if current_user.role == "security":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Охрана не может редактировать объекты")
    db_obj = db.query(models.Object).filter(models.Object.id_obj == obj_id).first()
    if not db_obj:
        raise HTTPException(status_code=404, detail="Object not found")
    for key, value in obj.model_dump().items():
        setattr(db_obj, key, value)
    db.commit()
    db.refresh(db_obj)
    return db_obj

@app.delete("/objects/{obj_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_object(obj_id: int, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    if current_user.role == "security":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Охрана не может удалять объекты")
    db_obj = db.query(models.Object).filter(models.Object.id_obj == obj_id).first()
    if not db_obj:
        raise HTTPException(status_code=404, detail="Object not found")
    db.delete(db_obj)
    db.commit()
    return None

@app.get("/staff/", response_model=List[schemas.StaffResponse], status_code=status.HTTP_200_OK)
def read_staff_list(skip: int = 0, limit: int = 100, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    return db.query(models.Staff).offset(skip).limit(limit).all()

@app.post("/staff/", response_model=schemas.StaffResponse, status_code=status.HTTP_201_CREATED)
def create_staff_by_admin(staff: schemas.StaffCreate, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    if current_user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Только администратор может добавлять сотрудников напрямую")
    
    if db.query(models.Staff).filter(models.Staff.login == staff.login).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Логин занят")
    if db.query(models.Staff).filter(models.Staff.email == staff.email).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Почта уже зарегистрирована")
    
    db_staff = models.Staff(
        surname=staff.surname, name=staff.name, patronymic=staff.patronymic,
        position=staff.position, phonenum=staff.phonenum, login=staff.login,
        email=staff.email, role=staff.role
    )
    db.add(db_staff)
    db.flush() # фиксируем в сессии, чтобы логин был доступен для StaffAuth
    
    hashed_password = get_password_hash(staff.password)
    db_auth = models.StaffAuth(login=staff.login, password_hash=hashed_password)
    db.add(db_auth)
    
    db.commit()
    db.refresh(db_staff)
    return db_staff

@app.get("/staff/{staff_id}", response_model=schemas.StaffResponse, status_code=status.HTTP_200_OK)
def read_staff(staff_id: int, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    db_staff = db.query(models.Staff).filter(models.Staff.id_s == staff_id).first()
    if not db_staff:
        raise HTTPException(status_code=404, detail="Staff not found")
    return db_staff

@app.put("/staff/{id_s}", response_model=schemas.StaffResponse)
def update_staff(id_s: int, staff_data: schemas.StaffUpdate, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    db_staff = db.query(models.Staff).filter(models.Staff.id_s == id_s).first()
    if not db_staff:
        raise HTTPException(status_code=404, detail="Сотрудник не найден")

    if staff_data.email != db_staff.email:
        if db.query(models.Staff).filter(models.Staff.email == staff_data.email).first():
             raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Новая почта уже занята другим пользователем")
             
        if not staff_data.code:
             raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="email_code_required")
             
        code_record = db.query(models.RegisterCode).filter(models.RegisterCode.email == staff_data.email).order_by(models.RegisterCode.created_at.desc()).first()
        if not code_record or code_record.expires_at < datetime.now(timezone.utc) or not verify_password(staff_data.code, code_record.code_hash):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Неверный или просроченный код подтверждения почты")
        
        db.query(models.RegisterCode).filter(models.RegisterCode.email == staff_data.email).delete()

    db_staff.surname = staff_data.surname
    db_staff.name = staff_data.name
    db_staff.patronymic = staff_data.patronymic
    db_staff.position = staff_data.position
    db_staff.phonenum = staff_data.phonenum
    db_staff.email = staff_data.email
    db_staff.login = staff_data.login
    db_staff.role = staff_data.role
    
    db.flush() 

    if staff_data.password:
        auth_record = db.query(models.StaffAuth).filter(models.StaffAuth.login == db_staff.login).first()
        if auth_record:
            auth_record.password_hash = get_password_hash(staff_data.password)
        else:
            db.add(models.StaffAuth(login=db_staff.login, password_hash=get_password_hash(staff_data.password)))

    db.commit()
    db.refresh(db_staff)
    return db_staff

@app.delete("/staff/{staff_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_staff(staff_id: int, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    db_staff = db.query(models.Staff).filter(models.Staff.id_s == staff_id).first()
    if not db_staff:
        raise HTTPException(status_code=404, detail="Staff not found")
    db.delete(db_staff)
    db.commit()
    return None

@app.post("/vulnerability_types/", response_model=schemas.VulTypeResponse, status_code=status.HTTP_201_CREATED)
def create_vul_type(vtype: schemas.VulTypeCreate, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    db_vtype = models.VulnerabilityType(**vtype.model_dump())
    db.add(db_vtype)
    db.commit()
    db.refresh(db_vtype)
    return db_vtype

@app.get("/vulnerability_types/", response_model=List[schemas.VulTypeResponse], status_code=status.HTTP_200_OK)
def read_vul_types(skip: int = 0, limit: int = 100, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    return db.query(models.VulnerabilityType).offset(skip).limit(limit).all()

@app.get("/vulnerability_types/{vt_id}", response_model=schemas.VulTypeResponse, status_code=status.HTTP_200_OK)
def read_vul_type(vt_id: int, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    db_vtype = db.query(models.VulnerabilityType).filter(models.VulnerabilityType.id_vultype == vt_id).first()
    if not db_vtype:
        raise HTTPException(status_code=404, detail="Type not found")
    return db_vtype

@app.put("/vulnerability_types/{vt_id}", response_model=schemas.VulTypeResponse, status_code=status.HTTP_200_OK)
def update_vul_type(vt_id: int, vtype: schemas.VulTypeCreate, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    db_vtype = db.query(models.VulnerabilityType).filter(models.VulnerabilityType.id_vultype == vt_id).first()
    if not db_vtype:
        raise HTTPException(status_code=404, detail="Type not found")
    db_vtype.type_name = vtype.type_name
    db.commit()
    db.refresh(db_vtype)
    return db_vtype

@app.delete("/vulnerability_types/{vt_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_vul_type(vt_id: int, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    db_vtype = db.query(models.VulnerabilityType).filter(models.VulnerabilityType.id_vultype == vt_id).first()
    if not db_vtype:
        raise HTTPException(status_code=404, detail="Type not found")
    db.delete(db_vtype)
    db.commit()
    return None

@app.post("/response_measures/", response_model=schemas.RespMeasureResponse, status_code=status.HTTP_201_CREATED)
def create_resp_meas(rmeas: schemas.RespMeasureCreate, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    db_rmeas = models.ResponseMeasure(**rmeas.model_dump())
    db.add(db_rmeas)
    db.commit()
    db.refresh(db_rmeas)
    return db_rmeas

@app.get("/response_measures/", response_model=List[schemas.RespMeasureResponse], status_code=status.HTTP_200_OK)
def read_resp_measures(skip: int = 0, limit: int = 100, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    return db.query(models.ResponseMeasure).offset(skip).limit(limit).all()

@app.get("/response_measures/{rm_id}", response_model=schemas.RespMeasureResponse, status_code=status.HTTP_200_OK)
def read_resp_measure(rm_id: int, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    db_rmeas = db.query(models.ResponseMeasure).filter(models.ResponseMeasure.id_meas == rm_id).first()
    if not db_rmeas:
        raise HTTPException(status_code=404, detail="Measure not found")
    return db_rmeas

@app.put("/response_measures/{rm_id}", response_model=schemas.RespMeasureResponse, status_code=status.HTTP_200_OK)
def update_resp_measure(rm_id: int, rmeas: schemas.RespMeasureCreate, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    db_rmeas = db.query(models.ResponseMeasure).filter(models.ResponseMeasure.id_meas == rm_id).first()
    if not db_rmeas:
        raise HTTPException(status_code=404, detail="Measure not found")
    db_rmeas.meas_name = rmeas.meas_name
    db_rmeas.time_reg = rmeas.time_reg
    db.commit()
    db.refresh(db_rmeas)
    return db_rmeas

@app.delete("/response_measures/{rm_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_resp_measure(rm_id: int, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    db_rmeas = db.query(models.ResponseMeasure).filter(models.ResponseMeasure.id_meas == rm_id).first()
    if not db_rmeas:
        raise HTTPException(status_code=404, detail="Measure not found")
    db.delete(db_rmeas)
    db.commit()
    return None

@app.post("/incidents/", response_model=schemas.IncidentResponse, status_code=status.HTTP_201_CREATED)
def create_incident(inc: schemas.IncidentCreate, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    ensure_assignee_match(current_user, inc.id_s)
    ensure_not_future(inc.inc_date, inc.inc_time)
    db_inc = models.Incident(**inc.model_dump())
    db.add(db_inc)
    db.commit()
    db.refresh(db_inc)
    return db_inc

@app.get("/incidents/", response_model=List[schemas.IncidentResponse], status_code=status.HTTP_200_OK)
def read_incidents(skip: int = 0, limit: int = 100, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    query = db.query(models.Incident)
    if current_user.role != "admin":
        query = query.filter(models.Incident.id_s == current_user.id_s)
    return query.offset(skip).limit(limit).all()

@app.get("/incidents/overdue", response_model=List[schemas.IncidentResponse], status_code=status.HTTP_200_OK)
def read_overdue_incidents(db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    query = db.query(models.Incident)
    if current_user.role != "admin":
        query = query.filter(models.Incident.id_s == current_user.id_s)

    incidents = query.all()
    now = datetime.now(timezone.utc)
    return [inc for inc in incidents if is_incident_overdue(inc.inc_date, inc.inc_time, inc.state, now)]

@app.get("/incidents/{inc_id}", response_model=schemas.IncidentResponse, status_code=status.HTTP_200_OK)
def read_incident(inc_id: int, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    db_inc = db.query(models.Incident).filter(models.Incident.id_inc == inc_id).first()
    if not db_inc:
        raise HTTPException(status_code=404, detail="Incident not found")
    ensure_assignee_access(current_user, db_inc.id_s)
    return db_inc

@app.put("/incidents/{inc_id}", response_model=schemas.IncidentResponse, status_code=status.HTTP_200_OK)
def update_incident(inc_id: int, inc: schemas.IncidentCreate, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    db_inc = db.query(models.Incident).filter(models.Incident.id_inc == inc_id).first()
    if not db_inc:
        raise HTTPException(status_code=404, detail="Incident not found")
    ensure_assignee_access(current_user, db_inc.id_s)
    ensure_assignee_match(current_user, inc.id_s)
    ensure_not_future(inc.inc_date, inc.inc_time)
    for key, value in inc.model_dump().items():
        setattr(db_inc, key, value)
    db.commit()
    db.refresh(db_inc)
    return db_inc

@app.delete("/incidents/{inc_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_incident(inc_id: int, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    db_inc = db.query(models.Incident).filter(models.Incident.id_inc == inc_id).first()
    if not db_inc:
        raise HTTPException(status_code=404, detail="Incident not found")
    ensure_assignee_access(current_user, db_inc.id_s)
    db.delete(db_inc)
    db.commit()
    return None

@app.post("/vulnerabilities/", response_model=schemas.VulnerabilityResponse, status_code=status.HTTP_201_CREATED)
def create_vulnerability(vul: schemas.VulnerabilityCreate, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    ensure_assignee_match(current_user, vul.id_s)
    db_vul = models.Vulnerability(**vul.model_dump())
    db.add(db_vul)
    db.commit()
    db.refresh(db_vul)
    return db_vul

@app.get("/vulnerabilities/", response_model=List[schemas.VulnerabilityResponse], status_code=status.HTTP_200_OK)
def read_vulnerabilities(skip: int = 0, limit: int = 100, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    query = db.query(models.Vulnerability)
    if current_user.role != "admin":
        query = query.filter(models.Vulnerability.id_s == current_user.id_s)
    return query.offset(skip).limit(limit).all()

@app.get("/vulnerabilities/{vul_id}", response_model=schemas.VulnerabilityResponse, status_code=status.HTTP_200_OK)
def read_vulnerability(vul_id: int, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    db_vul = db.query(models.Vulnerability).filter(models.Vulnerability.id_vul == vul_id).first()
    if not db_vul:
        raise HTTPException(status_code=404, detail="Vulnerability not found")
    ensure_assignee_access(current_user, db_vul.id_s)
    return db_vul

@app.put("/vulnerabilities/{vul_id}", response_model=schemas.VulnerabilityResponse, status_code=status.HTTP_200_OK)
def update_vulnerability(vul_id: int, vul: schemas.VulnerabilityCreate, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    db_vul = db.query(models.Vulnerability).filter(models.Vulnerability.id_vul == vul_id).first()
    if not db_vul:
        raise HTTPException(status_code=404, detail="Vulnerability not found")
    ensure_assignee_access(current_user, db_vul.id_s)
    ensure_assignee_match(current_user, vul.id_s)
    for key, value in vul.model_dump().items():
        setattr(db_vul, key, value)
    db.commit()
    db.refresh(db_vul)
    return db_vul

@app.delete("/vulnerabilities/{vul_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_vulnerability(vul_id: int, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    db_vul = db.query(models.Vulnerability).filter(models.Vulnerability.id_vul == vul_id).first()
    if not db_vul:
        raise HTTPException(status_code=404, detail="Vulnerability not found")
    ensure_assignee_access(current_user, db_vul.id_s)
    db.delete(db_vul)
    db.commit()
    return None

@app.post("/response_logs/", response_model=schemas.ResponseLogResponse, status_code=status.HTTP_201_CREATED)
def create_response_log(log: schemas.ResponseLogCreate, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    ensure_assignee_match(current_user, log.id_s)
    ensure_not_future(log.date_exec, log.time_exec)
    
    incident = db.query(models.Incident).filter(models.Incident.id_inc == log.id_inc).first()
    if not incident:
        raise HTTPException(status_code=404, detail="Инцидент не найден")
        
    if incident.state.lower() in ["закрыт", "closed", "resolved", "done", "отработан"]:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Нельзя добавить запись в журнал для закрытого инцидента")
        
    inc_dt = datetime.combine(incident.inc_date, incident.inc_time)
    log_dt = datetime.combine(log.date_exec, log.time_exec)
    if log_dt < inc_dt:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Время реагирования не может быть раньше времени регистрации инцидента")
    
    incident.state = "Закрыт"
    
    db_log = models.ResponseLog(**log.model_dump())
    db.add(db_log)
    db.commit()
    db.refresh(db_log)
    return db_log

@app.get("/response_logs/", response_model=List[schemas.ResponseLogResponse], status_code=status.HTTP_200_OK)
def read_response_logs(skip: int = 0, limit: int = 100, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    query = db.query(models.ResponseLog)
    if current_user.role != "admin":
        query = query.filter(models.ResponseLog.id_s == current_user.id_s)
    return query.offset(skip).limit(limit).all()

@app.get("/response_logs/{log_id}", response_model=schemas.ResponseLogResponse, status_code=status.HTTP_200_OK)
def read_response_log(log_id: int, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    db_log = db.query(models.ResponseLog).filter(models.ResponseLog.id_log == log_id).first()
    if not db_log:
        raise HTTPException(status_code=404, detail="Log entry not found")
    ensure_assignee_access(current_user, db_log.id_s)
    return db_log

@app.put("/response_logs/{log_id}", response_model=schemas.ResponseLogResponse, status_code=status.HTTP_200_OK)
def update_response_log(log_id: int, log: schemas.ResponseLogCreate, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    db_log = db.query(models.ResponseLog).filter(models.ResponseLog.id_log == log_id).first()
    if not db_log:
        raise HTTPException(status_code=404, detail="Log entry not found")
    ensure_assignee_access(current_user, db_log.id_s)
    ensure_assignee_match(current_user, log.id_s)
    ensure_not_future(log.date_exec, log.time_exec)
    
    incident = db.query(models.Incident).filter(models.Incident.id_inc == log.id_inc).first()
    if not incident:
        raise HTTPException(status_code=404, detail="Инцидент не найден")
        
    inc_dt = datetime.combine(incident.inc_date, incident.inc_time)
    log_dt = datetime.combine(log.date_exec, log.time_exec)
    if log_dt < inc_dt:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Время реагирования не может быть раньше времени регистрации инцидента")
        
    for key, value in log.model_dump().items():
        setattr(db_log, key, value)
    db.commit()
    db.refresh(db_log)
    return db_log

@app.delete("/response_logs/{log_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_response_log(log_id: int, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    db_log = db.query(models.ResponseLog).filter(models.ResponseLog.id_log == log_id).first()
    if not db_log:
        raise HTTPException(status_code=404, detail="Log entry not found")
    ensure_assignee_access(current_user, db_log.id_s)
    db.delete(db_log)
    db.commit()
    return None

@app.post("/register/send-code")
def register_send_code(req: schemas.RegisterSendCodeRequest, db: Session = Depends(get_db)):
    db.query(models.RegisterCode).filter(models.RegisterCode.email == req.email).delete()
    
    code = generate_2fa_code()
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=15)
    db_code = models.RegisterCode(
        email=req.email,
        code_hash=get_password_hash(code),
        expires_at=expires_at
    )
    db.add(db_code)
    db.commit()

    try:
        send_2fa_email(req.email, code)
    except Exception as exc:
        logger.exception("Ошибка отправки кода: %s", exc)
        db.delete(db_code)
        db.commit()
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Ошибка отправки кода на почту")

    return {"detail": "Код отправлен на почту"}

@app.post("/register", response_model=schemas.StaffResponse, status_code=status.HTTP_201_CREATED)
def register_user(staff: schemas.StaffCreate, db: Session = Depends(get_db)):
    if db.query(models.Staff).filter(models.Staff.login == staff.login).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Логин занят")
        
    if db.query(models.Staff).filter(models.Staff.email == staff.email).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Почта уже зарегистрирована")
        
    if not staff.code:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Код подтверждения обязателен")
        
    code_record = db.query(models.RegisterCode).filter(models.RegisterCode.email == staff.email).order_by(models.RegisterCode.created_at.desc()).first()
    if not code_record or code_record.expires_at < datetime.now(timezone.utc) or not verify_password(staff.code, code_record.code_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Неверный или просроченный код")
    
    db_staff = models.Staff(
        surname=staff.surname, name=staff.name, patronymic=staff.patronymic,
        position=staff.position, phonenum=staff.phonenum, login=staff.login,
        email=staff.email, role=staff.role
    )
    db.add(db_staff)
    db.flush()
    
    db_auth = models.StaffAuth(login=staff.login, password_hash=get_password_hash(staff.password))
    db.add(db_auth)

    db.query(models.RegisterCode).filter(models.RegisterCode.email == staff.email).delete()
    db.commit()
    db.refresh(db_staff)
    return db_staff

@app.post("/login", response_model=schemas.Login2FAInitResponse)
def login_for_access_token(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(models.Staff).filter(models.Staff.login == form_data.username).first()
    auth_record = db.query(models.StaffAuth).filter(models.StaffAuth.login == form_data.username).first()
    
    if not user or not auth_record or not verify_password(form_data.password, auth_record.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Неверный логин или пароль",
            headers={"WWW-Authenticate": "Bearer"},
        )

    db.query(models.Login2FACode).filter(
        models.Login2FACode.id_s == user.id_s,
        models.Login2FACode.used_at.is_(None)
    ).delete(synchronize_session=False)

    code = generate_2fa_code()
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=TWO_FACTOR_CODE_EXPIRE_MINUTES)
    db_code = models.Login2FACode(
        id_s=user.id_s,
        code_hash=get_password_hash(code),
        expires_at=expires_at
    )
    db.add(db_code)
    db.commit()

    try:
        send_2fa_email(user.email, code)
    except Exception as exc:
        logger.exception("Ошибка отправки 2FA-кода: %s", exc)
        db.delete(db_code)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Не удалось отправить код подтверждения."
        )

    return {
        "two_factor_required": True,
        "login": user.login,
        "detail": "Код подтверждения отправлен на вашу почту"
    }

@app.post("/login/verify", response_model=schemas.Token)
def verify_login_2fa(payload: schemas.Login2FAVerifyRequest, db: Session = Depends(get_db)):
    user = db.query(models.Staff).filter(models.Staff.login == payload.login).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Неверный код или логин")

    code_record = db.query(models.Login2FACode).filter(
        models.Login2FACode.id_s == user.id_s,
        models.Login2FACode.used_at.is_(None)
    ).order_by(models.Login2FACode.created_at.desc()).first()

    if not code_record:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Код подтверждения не найден")

    now = datetime.now(timezone.utc)
    if code_record.expires_at < now or not verify_password(payload.code, code_record.code_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Неверный или просроченный код")

    code_record.used_at = now
    db.commit()

    access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        data={"sub": user.login, "role": user.role}, expires_delta=access_token_expires
    )
    return {"access_token": access_token, "token_type": "bearer"}

@app.post("/refresh", response_model=schemas.Token)
def refresh_token(current_user: models.Staff = Depends(get_current_user)):
    access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        data={"sub": current_user.login, "role": current_user.role}, expires_delta=access_token_expires
    )
    return {"access_token": access_token, "token_type": "bearer"}

@app.get("/profile", response_model=schemas.StaffResponse)
def read_users_me(current_user: models.Staff = Depends(get_current_user)):
    return current_user

@app.post("/password-recovery/send-code")
def send_recovery_code(req: schemas.RegisterSendCodeRequest, db: Session = Depends(get_db)):
    user = db.query(models.Staff).filter(models.Staff.email == req.email).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Пользователь с такой почтой не найден")

    db.query(models.PasswordRecoveryCode).filter(models.PasswordRecoveryCode.email == req.email).delete()
    
    code = generate_2fa_code()
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=15)
    db_code = models.PasswordRecoveryCode(
        email=req.email,
        code_hash=get_password_hash(code),
        expires_at=expires_at
    )
    db.add(db_code)
    db.commit()

    try:
        send_2fa_email(req.email, code)
    except Exception as exc:
        logger.exception("Ошибка отправки кода восстановления: %s", exc)
        db.delete(db_code)
        db.commit()
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Ошибка отправки кода на почту")

    return {"detail": "Код восстановления отправлен на почту"}

@app.post("/password-recovery/reset")
def reset_password(req: schemas.PasswordResetRequest, db: Session = Depends(get_db)):
    user = db.query(models.Staff).filter(models.Staff.email == req.email).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Пользователь не найден")

    code_record = db.query(models.PasswordRecoveryCode).filter(models.PasswordRecoveryCode.email == req.email).order_by(models.PasswordRecoveryCode.created_at.desc()).first()
    if not code_record or code_record.expires_at < datetime.now(timezone.utc) or not verify_password(req.code, code_record.code_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Неверный или просроченный код")

    if len(req.new_password) < 7 or not re.search(r'\d', req.new_password) or not re.search(r'[!@#$%^&*()_+={}\[\]:;"\'<>,.?/\\|`~-]', req.new_password):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Пароль должен быть не менее 7 символов, содержать хотя бы одну цифру и спецсимвол")

    auth_record = db.query(models.StaffAuth).filter(models.StaffAuth.login == user.login).first()
    if auth_record:
        auth_record.password_hash = get_password_hash(req.new_password)
    else:
        db.add(models.StaffAuth(login=user.login, password_hash=get_password_hash(req.new_password)))
        
    db.query(models.PasswordRecoveryCode).filter(models.PasswordRecoveryCode.email == req.email).delete()
    db.commit()
    
    return {"detail": "Пароль успешно изменен"}
