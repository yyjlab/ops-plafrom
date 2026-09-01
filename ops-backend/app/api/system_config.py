from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import get_db, require_system_admin
from app.schemas.common import ApiResponse
from app.schemas.system_config import SystemConfigUpdate
from app.services.system_config_service import get_system_config, save_system_config

router = APIRouter(prefix="/api/v1/system/config", tags=["系统管理 - 系统配置"])


@router.get("")
def read_system_config(db: Session = Depends(get_db), _=Depends(require_system_admin)):
    return ApiResponse.ok(data=get_system_config(db))


@router.put("")
def update_system_config(data: SystemConfigUpdate, db: Session = Depends(get_db), current_user=Depends(require_system_admin)):
    return ApiResponse.ok(data=save_system_config(db, data, current_user.id), msg="系统配置已保存")
