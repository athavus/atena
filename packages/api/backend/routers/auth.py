from datetime import timedelta
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Response,
    UploadFile,
    status,
)
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from backend.core.database import get_db
from backend.core.security import (
    ACCESS_TOKEN_EXPIRE_MINUTES,
    ALGORITHM,
    SECRET_KEY,
    create_access_token,
    get_password_hash,
    verify_password,
)
from shared import models, schemas

router = APIRouter(tags=["Auth"])

ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_UPLOAD_BYTES = 5 * 1024 * 1024

# --- DEPENDENCIES ---
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")

def get_current_user(
    token: Annotated[str, Depends(oauth2_scheme)],
    db: Annotated[Session, Depends(get_db)],
):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        email: str = payload.get("sub")
        if email is None:
            raise credentials_exception
        token_data = schemas.TokenData(email=email)
    except JWTError:
        raise credentials_exception
        
    user = db.query(models.User).filter(models.User.email == token_data.email).first()
    if user is None:
        raise credentials_exception
    return user

DbSession = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[models.User, Depends(get_current_user)]

# --- ENDPOINTS ---

@router.post("/register", response_model=schemas.User)
def register(user: schemas.UserCreate, db: DbSession):
    db_user = db.query(models.User).filter(models.User.email == user.email).first()
    if db_user:
        raise HTTPException(status_code=400, detail="Email already registered")
    
    hashed_password = get_password_hash(user.password)
    new_user = models.User(
        email=user.email, 
        hashed_password=hashed_password,
        name=user.name
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return new_user


@router.post("/token", response_model=schemas.Token)
def login_for_access_token(
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
    db: DbSession,
):
    user = db.query(models.User).filter(models.User.email == form_data.username).first()
    if not user or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        data={"sub": user.email}, expires_delta=access_token_expires
    )
    return {"access_token": access_token, "token_type": "bearer"}


@router.get("/me", response_model=schemas.User)
def read_users_me(current_user: CurrentUser):
    return current_user


@router.patch("/profile", response_model=schemas.User)
def update_profile(
    profile_data: schemas.ProfileUpdate,
    db: DbSession,
    current_user: CurrentUser,
):
    if profile_data.name is not None:
        current_user.name = profile_data.name
    
    db.commit()
    db.refresh(current_user)
    return current_user


@router.post("/profile/photo")
async def upload_profile_photo(
    file: Annotated[UploadFile, File(...)],
    db: DbSession,
    current_user: CurrentUser,
):
    if file.content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Formato de imagem inválido. Utilize JPEG, PNG ou WEBP.",
        )

    # Lê no máximo MAX_UPLOAD_BYTES + 1 para evitar consumo excessivo de memória
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail="Arquivo excede o limite máximo de 5 MB.",
        )

    # Atualiza o usuário
    current_user.profile_pic = content
    db.commit()

    return {"message": "Foto de perfil atualizada com sucesso"}


@router.delete("/profile/photo")
async def delete_profile_photo(
    db: DbSession,
    current_user: CurrentUser,
):
    current_user.profile_pic = None
    db.commit()
    return {"message": "Foto de perfil removida com sucesso"}


@router.get("/profile/photo/{user_id}")
async def get_profile_photo(user_id: int, db: DbSession):
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user or not user.profile_pic:
        # Se não houver foto, podemos retornar um 404 ou um placeholder
        # Aqui, vamos lançar 404 para o app tratar
        raise HTTPException(status_code=404, detail="Foto não encontrada")
    
    return Response(content=user.profile_pic, media_type="image/jpeg")
