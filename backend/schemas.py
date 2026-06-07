from pydantic import BaseModel, Field, EmailStr, field_validator
from typing import Optional, List
from datetime import date, time, datetime

ALLOWED_DOMAINS = ["gmail.com", "mail.ru", "yandex.ru"]

def validate_email_domain(email: str) -> str:
    domain = email.split('@')[-1].lower()
    if domain not in ALLOWED_DOMAINS:
        raise ValueError("Разрешены только почты @gmail.com, @mail.ru, @yandex.ru")
    return email

class ObjectBase(BaseModel):
    obj_name: str
    obj_type: str
    location: Optional[str] = None

class ObjectCreate(ObjectBase):
    pass

class ObjectResponse(ObjectBase):
    id_obj: int
    class Config:
        from_attributes = True

class StaffBase(BaseModel):
    surname: str
    name: str
    patronymic: Optional[str] = None
    position: str
    phonenum: str
    login: str
    email: EmailStr
    role: str = "user"

    @field_validator('email')
    def validate_email(cls, v):
        return validate_email_domain(v)

class StaffCreate(StaffBase):
    password: str
    code: Optional[str] = None # Для админа код не нужен

class StaffResponse(StaffBase):
    id_s: int
    class Config:
        from_attributes = True

class StaffUpdate(StaffBase):
    password: Optional[str] = None
    code: Optional[str] = None # Код нужен только если меняется email

class VulTypeBase(BaseModel):
    type_name: str

class VulTypeCreate(VulTypeBase):
    pass

class VulTypeResponse(VulTypeBase):
    id_vultype: int
    class Config:
        from_attributes = True

class RespMeasureBase(BaseModel):
    meas_name: str
    time_reg: Optional[int] = None

class RespMeasureCreate(RespMeasureBase):
    pass

class RespMeasureResponse(RespMeasureBase):
    id_meas: int
    class Config:
        from_attributes = True

class IncidentBase(BaseModel):
    id_obj: Optional[int] = None
    id_s: Optional[int] = None
    inc_type: str
    inc_date: date
    inc_time: time
    threat_lvl: int = Field(..., ge=1, le=10)
    state: str

class IncidentCreate(IncidentBase):
    pass

class IncidentResponse(IncidentBase):
    id_inc: int
    class Config:
        from_attributes = True

class VulnerabilityBase(BaseModel):
    id_s: Optional[int] = None
    id_vultype: Optional[int] = None
    sw_ver: Optional[str] = None
    fix_status: str

class VulnerabilityCreate(VulnerabilityBase):
    pass

class VulnerabilityResponse(VulnerabilityBase):
    id_vul: int
    class Config:
        from_attributes = True

class ResponseLogBase(BaseModel):
    id_inc: Optional[int] = None
    id_meas: Optional[int] = None
    id_s: Optional[int] = None
    date_exec: date
    time_exec: time
    result: Optional[str] = None

class ResponseLogCreate(ResponseLogBase):
    pass

class ResponseLogResponse(ResponseLogBase):
    id_log: int
    class Config:
        from_attributes = True

class Token(BaseModel):
    access_token: str
    token_type: str

class TokenData(BaseModel):
    login: Optional[str] = None

class Login2FAInitResponse(BaseModel):
    two_factor_required: bool = True
    login: str
    detail: str

class Login2FAVerifyRequest(BaseModel):
    login: str
    code: str = Field(..., min_length=6, max_length=6)

class RegisterSendCodeRequest(BaseModel):
    email: EmailStr

    @field_validator('email')
    def validate_email(cls, v):
        return validate_email_domain(v)

class PasswordResetRequest(BaseModel):
    email: EmailStr
    code: str = Field(..., min_length=6, max_length=6)
    new_password: str

class SystemLogResponse(BaseModel):
    id_log: int
    id_s: Optional[int] = None
    action: str
    timestamp: datetime
    class Config:
        from_attributes = True

class SystemLogPaginated(BaseModel):
    total: int
    items: List[SystemLogResponse]
