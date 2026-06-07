from fastapi import FastAPI, Depends, HTTPException, status, Request
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from sqlalchemy.orm import Session
from sqlalchemy import cast, Date, text
from sqlalchemy.exc import IntegrityError
from typing import List, Optional
from fastapi.middleware.cors import CORSMiddleware
from datetime import timedelta, datetime, timezone, date, time
import logging
import smtplib
import re
import asyncio
import os

import models
import schemas
from database import engine, get_db, SessionLocal
from incident_utils import is_incident_overdue

from fastapi.security import OAuth2PasswordRequestForm
from auth import (
    get_password_hash, verify_password, create_access_token,
    get_current_user, ACCESS_TOKEN_EXPIRE_MINUTES, generate_2fa_code,
    send_2fa_email, TWO_FACTOR_CODE_EXPIRE_MINUTES
)

from slowapi import Limiter
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

models.Base.metadata.create_all(bind=engine)
logger = logging.getLogger(__name__)

# --- Логика резервного копирования ---
BACKUP_DIR = "/app/backups"
os.makedirs(BACKUP_DIR, exist_ok=True)

async def run_backup(is_manual=False, user_id=None):
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"backup_{timestamp}.dump"
    filepath = os.path.join(BACKUP_DIR, filename)
    env = os.environ.copy()
    env["PGPASSWORD"] = "nvrff"
    try:
        process = await asyncio.create_subprocess_exec(
            "pg_dump", "-U", "nvrff", "-h", "db", "-p", "5432", "-F", "c", "--exclude-table-data=system_log", "--no-owner", "--no-privileges", "-f", filepath, "securityhub",
            env=env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )
        stdout, stderr = await process.communicate()
        if process.returncode == 0:
            db = SessionLocal()
            action_text = f"Резервное копирование: Создана копия {filename} (Вручную)" if is_manual else f"Резервное копирование: Автоматически создана копия {filename}"
            log_action(db, user_id, action_text)
            db.close()
        else:
            logger.error(f"Ошибка pg_dump: {stderr.decode()}")
    except Exception as e:
        logger.error(f"Исключение при бэкапе: {e}")

async def run_restore(filename: str, current_user_id: int):
    filepath = os.path.join(BACKUP_DIR, filename)
    env = os.environ.copy()
    env["PGPASSWORD"] = "nvrff"
    
    # 1. Сохраняем текущие логи в память
    db_save = SessionLocal()
    saved_logs = []
    try:
        current_logs = db_save.query(models.SystemLog).order_by(models.SystemLog.timestamp.asc()).all()
        for log in current_logs:
            saved_logs.append({
                "id_s": log.id_s,
                "action": log.action,
                "timestamp": log.timestamp
            })
    except Exception as e:
        logger.warning(f"Не удалось сохранить текущие логи перед восстановлением: {e}")
    finally:
        db_save.close()

    # 2. Отключаем клиентов
    db_term = SessionLocal()
    try:
        db_term.execute(text("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = 'securityhub' AND pid <> pg_backend_pid();"))
        db_term.commit()
    except Exception as e:
        logger.warning(f"Ошибка при закрытии активных соединений: {e}")
    finally:
        db_term.close()
        
    engine.dispose() 
    
    # 3. Восстановление
    try:
        process = await asyncio.create_subprocess_exec(
            "pg_restore", "-U", "nvrff", "-h", "db", "-p", "5432", "-d", "securityhub", "--clean", "--if-exists", "--no-owner", "--no-privileges", filepath,
            env=env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )
        stdout, stderr = await process.communicate()
        
        if process.returncode in [0, 1]:
            # 4. Возврат логов
            db_restore = SessionLocal()
            try:
                db_restore.execute(text("TRUNCATE TABLE system_log RESTART IDENTITY CASCADE;"))
                valid_staff_ids = {row[0] for row in db_restore.query(models.Staff.id_s).all()}
                
                for log_data in saved_logs:
                    s_id = log_data["id_s"]
                    if s_id is not None and s_id not in valid_staff_ids:
                        s_id = None
                    new_log = models.SystemLog(id_s=s_id, action=log_data["action"], timestamp=log_data["timestamp"])
                    db_restore.add(new_log)
                
                restore_log = models.SystemLog(
                    id_s=current_user_id, 
                    action=f"Изменения данных: Успешное восстановление БД из файла {filename}", 
                    timestamp=datetime.now(timezone.utc)
                )
                db_restore.add(restore_log)
                db_restore.commit()
            except Exception as e:
                logger.error(f"Ошибка при возврате логов: {e}")
                db_restore.rollback()
            finally:
                db_restore.close()
        else:
            error_msg = stderr.decode('utf-8', errors='replace')
            raise Exception(f"Restore failed with code {process.returncode}: {error_msg}")
    except Exception as e:
        logger.error(f"Исключение при восстановлении: {e}")
        raise HTTPException(status_code=500, detail=f"Ошибка восстановления: {e}")

async def backup_routine():
    while True:
        await asyncio.sleep(6 * 60 * 60) # Каждые 6 часов
        await run_backup(is_manual=False)

def init_admin():
    db = SessionLocal()
    try:
        admin_login = "nvrff"
        admin_user = db.query(models.Staff).filter(models.Staff.login == admin_login).first()
        if not admin_user:
            new_admin = models.Staff(
                surname="Неверов",
                name="Андрей",
                patronymic="Дмитриевич",
                position="Администратор БД",
                phonenum="79059095577",
                email="neverov.andrey11102006@gmail.com",
                login=admin_login,
                role="admin"
            )
            db.add(new_admin)
            db.flush()
            db_auth = models.StaffAuth(login=admin_login, password_hash=get_password_hash("nvrff1!"))
            db.add(db_auth)
            db.commit()
            logger.info("Хардкод-пользователь (admin) успешно создан.")
    except Exception as e:
        logger.error(f"Ошибка при создании администратора: {e}")
        db.rollback()
    finally:
        db.close()

init_admin()

# --- Настройка защиты API ---
limiter = Limiter(key_func=get_remote_address)

app = FastAPI(title="Security API")
app.state.limiter = limiter
app.add_middleware(SlowAPIMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"], 
)

@app.on_event("startup")
async def startup_event():
    asyncio.create_task(backup_routine())

offline_logs = []

def log_action(db: Session, user_id: Optional[int], action: str):
    global offline_logs
    current_time = datetime.now(timezone.utc)
    try:
        if offline_logs:
            for log_entry in offline_logs:
                db.add(models.SystemLog(id_s=log_entry['id_s'], action=log_entry['action'], timestamp=log_entry['timestamp']))
            offline_logs.clear()
            
        db_log = models.SystemLog(id_s=user_id, action=action, timestamp=current_time)
        db.add(db_log)
        db.commit()
    except Exception as e:
        logger.error("Ошибка при записи в системный лог (БД недоступна): %s", e)
        db.rollback()
        offline_logs.append({"id_s": user_id, "action": action, "timestamp": current_time})

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    db = SessionLocal()
    log_action(db, None, "Ошибки валидации: Попытка отправки некорректных данных")
    db.close()
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"detail": "Ошибка валидации данных. Проверьте правильность заполнения полей."}
    )

@app.exception_handler(RateLimitExceeded)
async def custom_rate_limit_exceeded_handler(request: Request, exc: RateLimitExceeded):
    db = SessionLocal()
    log_action(db, None, f"Подозрительные действия: превышен лимит запросов с IP {request.client.host}")
    db.close()
    return JSONResponse(status_code=429, content={"detail": "Слишком много запросов"})

@app.middleware("http")
async def catch_exceptions_middleware(request: Request, call_next):
    try:
        return await call_next(request)
    except Exception as e:
        error_msg = str(e).lower()
        if "operationalerror" in error_msg or "could not connect" in error_msg or "connection refused" in error_msg:
            action = "Недоступность базы данных"
        else:
            action = f"Ошибка сервера: {str(e)[:100]}"
            
        db = SessionLocal()
        log_action(db, None, action)
        db.close()
        
        return JSONResponse(status_code=500, content={"detail": action})

NOVOSIBIRSK_TZ = timezone(timedelta(hours=7))

def ensure_assignee_access(current_user: models.Staff, record_id_s: int):
    if current_user.role != "admin" and record_id_s != current_user.id_s:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Доступ запрещен. Вы не являетесь ответственным.")

def ensure_assignee_match(current_user: models.Staff, assignee_id: int):
    if current_user.role != "admin" and assignee_id != current_user.id_s:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Вы можете назначать ответственным только себя")

def ensure_not_future(d: date, t: time):
    now_nsk = datetime.now(NOVOSIBIRSK_TZ)
    input_dt_nsk = datetime.combine(d, t).replace(tzinfo=NOVOSIBIRSK_TZ)
    if input_dt_nsk > now_nsk:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Указаны дата или время из будущего (по времени Новосибирска)")

@app.post("/objects/", response_model=schemas.ObjectResponse, status_code=status.HTTP_201_CREATED)
def create_object(obj: schemas.ObjectCreate, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    if current_user.role == "security":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Охрана не может добавлять объекты")
        
    db_obj = models.Object(**obj.model_dump())
    db.add(db_obj)
    db.commit()
    db.refresh(db_obj)
    log_action(db, current_user.id_s, f"Создан объект: {db_obj.obj_name}")
    return db_obj

@app.get("/objects/", response_model=List[schemas.ObjectResponse], status_code=status.HTTP_200_OK)
def read_objects(skip: int = 0, limit: int = 100, sort_order: str = "asc", db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    query = db.query(models.Object)
    if sort_order == "desc":
        query = query.order_by(models.Object.id_obj.desc())
    else:
        query = query.order_by(models.Object.id_obj.asc())
    return query.offset(skip).limit(limit).all()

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
    log_action(db, current_user.id_s, f"Изменения данных: Обновлен объект (ID: {obj_id})")
    return db_obj

@app.delete("/objects/{obj_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_object(obj_id: int, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    if current_user.role == "security":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Охрана не может удалять объекты")
    db_obj = db.query(models.Object).filter(models.Object.id_obj == obj_id).first()
    if not db_obj:
        raise HTTPException(status_code=404, detail="Object not found")
    obj_name = db_obj.obj_name
    db.delete(db_obj)
    db.commit()
    log_action(db, current_user.id_s, f"Удаление записей: Удален объект (ID: {obj_id}, Название: {obj_name})")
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
    db.flush() 
    
    hashed_password = get_password_hash(staff.password)
    db_auth = models.StaffAuth(login=staff.login, password_hash=hashed_password)
    db.add(db_auth)
    
    db.commit()
    db.refresh(db_staff)
    log_action(db, current_user.id_s, f"Изменения данных: Добавлен сотрудник {db_staff.login}")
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
    log_action(db, current_user.id_s, f"Изменения данных: Обновлен профиль сотрудника (ID: {id_s})")
    return db_staff

@app.delete("/staff/{staff_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_staff(staff_id: int, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    db_staff = db.query(models.Staff).filter(models.Staff.id_s == staff_id).first()
    if not db_staff:
        raise HTTPException(status_code=404, detail="Staff not found")
    staff_login = db_staff.login
    db.delete(db_staff)
    db.commit()
    log_action(db, current_user.id_s, f"Удаление записей: Удален сотрудник {staff_login}")
    return None

@app.post("/vulnerability_types/", response_model=schemas.VulTypeResponse, status_code=status.HTTP_201_CREATED)
def create_vul_type(vtype: schemas.VulTypeCreate, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    db_vtype = models.VulnerabilityType(**vtype.model_dump())
    db.add(db_vtype)
    db.commit()
    db.refresh(db_vtype)
    log_action(db, current_user.id_s, f"Изменения данных: Создан тип уязвимости {db_vtype.type_name}")
    return db_vtype

@app.get("/vulnerability_types/", response_model=List[schemas.VulTypeResponse], status_code=status.HTTP_200_OK)
def read_vul_types(skip: int = 0, limit: int = 100, sort_order: str = "asc", db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    query = db.query(models.VulnerabilityType)
    if sort_order == "desc":
        query = query.order_by(models.VulnerabilityType.id_vultype.desc())
    else:
        query = query.order_by(models.VulnerabilityType.id_vultype.asc())
    return query.offset(skip).limit(limit).all()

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
    log_action(db, current_user.id_s, f"Изменения данных: Обновлен тип уязвимости (ID: {vt_id})")
    return db_vtype

@app.delete("/vulnerability_types/{vt_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_vul_type(vt_id: int, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    db_vtype = db.query(models.VulnerabilityType).filter(models.VulnerabilityType.id_vultype == vt_id).first()
    if not db_vtype:
        raise HTTPException(status_code=404, detail="Type not found")
    try:
        db.delete(db_vtype)
        db.commit()
        log_action(db, current_user.id_s, f"Удаление записей: Удален тип уязвимости (ID: {vt_id})")
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Тип уязвимости не может быть удален. Он существует в записи уязвимости.")
    return None

@app.post("/response_measures/", response_model=schemas.RespMeasureResponse, status_code=status.HTTP_201_CREATED)
def create_resp_meas(rmeas: schemas.RespMeasureCreate, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    db_rmeas = models.ResponseMeasure(**rmeas.model_dump())
    db.add(db_rmeas)
    db.commit()
    db.refresh(db_rmeas)
    log_action(db, current_user.id_s, f"Изменения данных: Создана мера реагирования {db_rmeas.meas_name}")
    return db_rmeas

@app.get("/response_measures/", response_model=List[schemas.RespMeasureResponse], status_code=status.HTTP_200_OK)
def read_resp_measures(skip: int = 0, limit: int = 100, sort_order: str = "asc", db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    query = db.query(models.ResponseMeasure)
    if sort_order == "desc":
        query = query.order_by(models.ResponseMeasure.id_meas.desc())
    else:
        query = query.order_by(models.ResponseMeasure.id_meas.asc())
    return query.offset(skip).limit(limit).all()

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
    log_action(db, current_user.id_s, f"Изменения данных: Обновлена мера реагирования (ID: {rm_id})")
    return db_rmeas

@app.delete("/response_measures/{rm_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_resp_measure(rm_id: int, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    db_rmeas = db.query(models.ResponseMeasure).filter(models.ResponseMeasure.id_meas == rm_id).first()
    if not db_rmeas:
        raise HTTPException(status_code=404, detail="Measure not found")
    try:
        db.delete(db_rmeas)
        db.commit()
        log_action(db, current_user.id_s, f"Удаление записей: Удалена мера реагирования (ID: {rm_id})")
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Мера не может быть удалена. Она существует в записи инцидентов.")
    return None

@app.post("/incidents/", response_model=schemas.IncidentResponse, status_code=status.HTTP_201_CREATED)
def create_incident(inc: schemas.IncidentCreate, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    ensure_assignee_match(current_user, inc.id_s)
    ensure_not_future(inc.inc_date, inc.inc_time)
    db_inc = models.Incident(**inc.model_dump())
    db.add(db_inc)
    db.commit()
    db.refresh(db_inc)
    log_action(db, current_user.id_s, f"Изменения данных: Создан инцидент (ID: {db_inc.id_inc}, Тип: {db_inc.inc_type})")
    return db_inc

@app.get("/incidents/", response_model=List[schemas.IncidentResponse], status_code=status.HTTP_200_OK)
def read_incidents(
    skip: int = 0, 
    limit: int = 100, 
    sort_order: str = "asc",
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    threat_lvl: Optional[int] = None,
    state: Optional[str] = None,
    db: Session = Depends(get_db), 
    current_user: models.Staff = Depends(get_current_user)
):
    query = db.query(models.Incident)
    if current_user.role != "admin":
        query = query.filter(models.Incident.id_s == current_user.id_s)

    if start_date:
        query = query.filter(models.Incident.inc_date >= start_date)
    if end_date:
        query = query.filter(models.Incident.inc_date <= end_date)
    if threat_lvl:
        query = query.filter(models.Incident.threat_lvl == threat_lvl)
    if state:
        query = query.filter(models.Incident.state == state)

    if sort_order == "desc":
        query = query.order_by(models.Incident.id_inc.desc())
    else:
        query = query.order_by(models.Incident.id_inc.asc())

    return query.offset(skip).limit(limit).all()

@app.get("/incidents/overdue", response_model=List[schemas.IncidentResponse], status_code=status.HTTP_200_OK)
def read_overdue_incidents(db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    query = db.query(models.Incident)
    if current_user.role != "admin":
        query = query.filter(models.Incident.id_s == current_user.id_s)

    incidents = query.all()
    now = datetime.now(NOVOSIBIRSK_TZ)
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
    log_action(db, current_user.id_s, f"Изменения данных: Обновлен инцидент (ID: {inc_id})")
    return db_inc

@app.delete("/incidents/{inc_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_incident(inc_id: int, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    db_inc = db.query(models.Incident).filter(models.Incident.id_inc == inc_id).first()
    if not db_inc:
        raise HTTPException(status_code=404, detail="Incident not found")
    ensure_assignee_access(current_user, db_inc.id_s)
    db.delete(db_inc)
    db.commit()
    log_action(db, current_user.id_s, f"Удаление записей: Удален инцидент (ID: {inc_id})")
    return None

@app.post("/vulnerabilities/", response_model=schemas.VulnerabilityResponse, status_code=status.HTTP_201_CREATED)
def create_vulnerability(vul: schemas.VulnerabilityCreate, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    ensure_assignee_match(current_user, vul.id_s)
    db_vul = models.Vulnerability(**vul.model_dump())
    db.add(db_vul)
    db.commit()
    db.refresh(db_vul)
    log_action(db, current_user.id_s, f"Изменения данных: Создана уязвимость (ID: {db_vul.id_vul})")
    return db_vul

@app.get("/vulnerabilities/", response_model=List[schemas.VulnerabilityResponse], status_code=status.HTTP_200_OK)
def read_vulnerabilities(skip: int = 0, limit: int = 100, sort_order: str = "asc", db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    query = db.query(models.Vulnerability)
    if current_user.role != "admin":
        query = query.filter(models.Vulnerability.id_s == current_user.id_s)

    if sort_order == "desc":
        query = query.order_by(models.Vulnerability.id_vul.desc())
    else:
        query = query.order_by(models.Vulnerability.id_vul.asc())
        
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
    log_action(db, current_user.id_s, f"Изменения данных: Обновлена уязвимость (ID: {vul_id})")
    return db_vul

@app.delete("/vulnerabilities/{vul_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_vulnerability(vul_id: int, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    db_vul = db.query(models.Vulnerability).filter(models.Vulnerability.id_vul == vul_id).first()
    if not db_vul:
        raise HTTPException(status_code=404, detail="Vulnerability not found")
    ensure_assignee_access(current_user, db_vul.id_s)
    db.delete(db_vul)
    db.commit()
    log_action(db, current_user.id_s, f"Удаление записей: Удалена уязвимость (ID: {vul_id})")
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
    log_action(db, current_user.id_s, f"Изменения данных: Добавлена запись реагирования (ID инцидента: {log.id_inc})")
    return db_log

@app.get("/response_logs/", response_model=List[schemas.ResponseLogResponse], status_code=status.HTTP_200_OK)
def read_response_logs(
    skip: int = 0, 
    limit: int = 100, 
    sort_order: str = "asc",
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    db: Session = Depends(get_db), 
    current_user: models.Staff = Depends(get_current_user)
):
    query = db.query(models.ResponseLog)
    if current_user.role != "admin":
        query = query.filter(models.ResponseLog.id_s == current_user.id_s)
        
    if start_date:
        query = query.filter(models.ResponseLog.date_exec >= start_date)
    if end_date:
        query = query.filter(models.ResponseLog.date_exec <= end_date)

    if sort_order == "desc":
        query = query.order_by(models.ResponseLog.id_log.desc())
    else:
        query = query.order_by(models.ResponseLog.id_log.asc())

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
    log_action(db, current_user.id_s, f"Изменения данных: Обновлена запись реагирования (ID: {log_id})")
    return db_log

@app.delete("/response_logs/{log_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_response_log(log_id: int, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    db_log = db.query(models.ResponseLog).filter(models.ResponseLog.id_log == log_id).first()
    if not db_log:
        raise HTTPException(status_code=404, detail="Log entry not found")
    ensure_assignee_access(current_user, db_log.id_s)
    db.delete(db_log)
    db.commit()
    log_action(db, current_user.id_s, f"Удаление записей: Удалена запись реагирования (ID: {log_id})")
    return None

@app.post("/register/send-code")
@limiter.limit("3/minute")
def register_send_code(request: Request, req: schemas.RegisterSendCodeRequest, db: Session = Depends(get_db)):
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
@limiter.limit("5/minute")
def register_user(request: Request, staff: schemas.StaffCreate, db: Session = Depends(get_db)):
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
        email=staff.email, role="user"
    )
    db.add(db_staff)
    db.flush()
    
    db_auth = models.StaffAuth(login=staff.login, password_hash=get_password_hash(staff.password))
    db.add(db_auth)

    db.query(models.RegisterCode).filter(models.RegisterCode.email == staff.email).delete()
    db.commit()
    db.refresh(db_staff)
    log_action(db, db_staff.id_s, f"Изменения данных: Регистрация нового пользователя {staff.login}")
    return db_staff

@app.post("/login", response_model=schemas.Login2FAInitResponse)
@limiter.limit("5/minute")
def login_for_access_token(request: Request, form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(models.Staff).filter(models.Staff.login == form_data.username).first()
    auth_record = db.query(models.StaffAuth).filter(models.StaffAuth.login == form_data.username).first()
    
    if not user or not auth_record or not verify_password(form_data.password, auth_record.password_hash):
        log_action(db, None, f"Ошибки авторизации: неудачная попытка входа пользователя {form_data.username}")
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
@limiter.limit("5/minute")
def verify_login_2fa(request: Request, payload: schemas.Login2FAVerifyRequest, db: Session = Depends(get_db)):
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
        log_action(db, user.id_s, "Ошибки авторизации: неверный 2FA код")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Неверный или просроченный код")

    code_record.used_at = now
    db.commit()

    access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        data={"sub": user.login, "role": user.role}, expires_delta=access_token_expires
    )
    log_action(db, user.id_s, "Входы пользователей: Успешный вход в систему")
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
@limiter.limit("3/minute")
def send_recovery_code(request: Request, req: schemas.RegisterSendCodeRequest, db: Session = Depends(get_db)):
    user = db.query(models.Staff).filter(models.Staff.email == req.email).first()
    
    if not user:
        log_action(db, None, f"Подозрительные действия: попытка восстановления пароля для несуществующего email {req.email}")
        return {"detail": "Код восстановления отправлен на почту"}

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
@limiter.limit("5/minute")
def reset_password(request: Request, req: schemas.PasswordResetRequest, db: Session = Depends(get_db)):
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
    
    log_action(db, user.id_s, "Изменения данных: Успешное восстановление пароля")
    return {"detail": "Пароль успешно изменен"}

@app.get("/system_logs/", response_model=schemas.SystemLogPaginated, status_code=status.HTTP_200_OK)
def read_system_logs(
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    sort_order: str = "desc",
    skip: int = 0,
    limit: int = 10,
    db: Session = Depends(get_db),
    current_user: models.Staff = Depends(get_current_user)
):
    if current_user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Только администратор может просматривать системные логи")
    
    query = db.query(models.SystemLog)
    
    if start_date:
        query = query.filter(cast(models.SystemLog.timestamp, Date) >= start_date)
    if end_date:
        query = query.filter(cast(models.SystemLog.timestamp, Date) <= end_date)
        
    total = query.count()
    if sort_order == "asc":
        items = query.order_by(models.SystemLog.timestamp.asc()).offset(skip).limit(limit).all()
    else:
        items = query.order_by(models.SystemLog.timestamp.desc()).offset(skip).limit(limit).all()
    
    return {"total": total, "items": items}

# --- Эндпоинты Резервных Копий ---
@app.get("/backups/", status_code=status.HTTP_200_OK)
def list_backups(
    skip: int = 0, 
    limit: int = 10,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    current_user: models.Staff = Depends(get_current_user)
):
    if current_user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Доступ запрещен")
    files = []
    if os.path.exists(BACKUP_DIR):
        for f in os.listdir(BACKUP_DIR):
            if f.endswith(".dump"):
                filepath = os.path.join(BACKUP_DIR, f)
                file_time = datetime.fromtimestamp(os.path.getmtime(filepath))
                
                if start_date and file_time.date() < start_date:
                    continue
                if end_date and file_time.date() > end_date:
                    continue
                    
                files.append({
                    "filename": f,
                    "size": os.path.getsize(filepath),
                    "created_at": file_time.isoformat()
                })
    files.sort(key=lambda x: x["created_at"], reverse=True)
    total = len(files)
    paginated_files = files[skip : skip + limit]
    return {"total": total, "items": paginated_files}

@app.post("/backups/create", status_code=status.HTTP_200_OK)
async def manual_backup(current_user: models.Staff = Depends(get_current_user)):
    if current_user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Доступ запрещен")
    await run_backup(is_manual=True, user_id=current_user.id_s)
    return {"detail": "Резервная копия успешно создана"}

@app.post("/backups/restore/{filename}", status_code=status.HTTP_200_OK)
async def restore_backup(filename: str, current_user: models.Staff = Depends(get_current_user)):
    if current_user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Доступ запрещен")
    filepath = os.path.join(BACKUP_DIR, filename)
    if not os.path.exists(filepath):
        raise HTTPException(status_code=404, detail="Файл резервной копии не найден")
    await run_restore(filename, current_user.id_s)
    return {"detail": f"База данных успешно восстановлена из {filename}"}

@app.delete("/backups/{filename}", status_code=status.HTTP_204_NO_CONTENT)
def delete_backup(filename: str, db: Session = Depends(get_db), current_user: models.Staff = Depends(get_current_user)):
    if current_user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Доступ запрещен")
    filepath = os.path.join(BACKUP_DIR, filename)
    if not os.path.exists(filepath):
        raise HTTPException(status_code=404, detail="Файл резервной копии не найден")
    
    try:
        os.remove(filepath)
        log_action(db, current_user.id_s, f"Удаление записей: Удалена резервная копия {filename}")
    except Exception as e:
        logger.error(f"Ошибка при удалении бэкапа: {e}")
        raise HTTPException(status_code=500, detail="Ошибка при удалении файла")
    return None
