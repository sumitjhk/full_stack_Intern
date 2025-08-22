from fastapi import FastAPI, APIRouter, HTTPException, Depends, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import os
import logging
from pathlib import Path
from pydantic import BaseModel, Field, EmailStr, validator
from typing import List, Optional, Union
import uuid
from datetime import datetime, timedelta, timezone
import bcrypt
import jwt
from enum import Enum

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# MongoDB connection
mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]

# JWT Configuration
JWT_SECRET = os.environ.get('JWT_SECRET', 'your-secret-key-change-in-production')
JWT_ALGORITHM = 'HS256'
JWT_EXPIRATION_HOURS = 24

# Create the main app
app = FastAPI(title="Store Rating API")

# Create a router with the /api prefix
api_router = APIRouter(prefix="/api")

# Security
security = HTTPBearer()

# Enums
class UserRole(str, Enum):
    ADMIN = "admin"
    USER = "user" 
    STORE_OWNER = "store_owner"

# Models
class User(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str = Field(..., min_length=20, max_length=60)
    email: EmailStr
    address: str = Field(..., max_length=400)
    role: UserRole = UserRole.USER
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    
    @validator('name')
    def validate_name(cls, v):
        if len(v) < 20 or len(v) > 60:
            raise ValueError('Name must be between 20 and 60 characters')
        return v

class UserCreate(BaseModel):
    name: str = Field(..., min_length=20, max_length=60)
    email: EmailStr
    address: str = Field(..., max_length=400)
    password: str = Field(..., min_length=8, max_length=16)
    role: Optional[UserRole] = UserRole.USER
    
    @validator('password')
    def validate_password(cls, v):
        if len(v) < 8 or len(v) > 16:
            raise ValueError('Password must be between 8 and 16 characters')
        if not any(c.isupper() for c in v):
            raise ValueError('Password must contain at least one uppercase letter')
        if not any(c in '!@#$%^&*()_+-=[]{}|;:,.<>?' for c in v):
            raise ValueError('Password must contain at least one special character')
        return v

class UserLogin(BaseModel):
    email: EmailStr
    password: str

class UserUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=20, max_length=60)
    address: Optional[str] = Field(None, max_length=400)
    password: Optional[str] = Field(None, min_length=8, max_length=16)

class Store(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str = Field(..., min_length=1, max_length=100)
    email: EmailStr
    address: str = Field(..., max_length=400)
    owner_id: str
    average_rating: float = 0.0
    total_ratings: int = 0
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class StoreCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    email: EmailStr
    address: str = Field(..., max_length=400)
    owner_id: str

class Rating(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    user_id: str
    store_id: str
    rating: int = Field(..., ge=1, le=5)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class RatingSubmit(BaseModel):
    store_id: str
    rating: int = Field(..., ge=1, le=5)

class Token(BaseModel):
    access_token: str
    token_type: str
    user: User

class DashboardStats(BaseModel):
    total_users: int
    total_stores: int
    total_ratings: int

# Helper Functions
def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

def verify_password(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode('utf-8'), hashed.encode('utf-8'))

def create_access_token(user_data: dict) -> str:
    expire = datetime.now(timezone.utc) + timedelta(hours=JWT_EXPIRATION_HOURS)
    to_encode = user_data.copy()
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, JWT_SECRET, algorithm=JWT_ALGORITHM)

async def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)) -> User:
    try:
        token = credentials.credentials
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        user_id = payload.get("user_id")
        if user_id is None:
            raise HTTPException(status_code=401, detail="Invalid token")
        
        user_data = await db.users.find_one({"id": user_id})
        if user_data is None:
            raise HTTPException(status_code=401, detail="User not found")
        
        return User(**user_data)
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")

async def get_admin_user(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Admin access required")
    return current_user

async def get_store_owner(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role != UserRole.STORE_OWNER:
        raise HTTPException(status_code=403, detail="Store owner access required")
    return current_user

# MongoDB Data Preparation
def prepare_for_mongo(data):
    if isinstance(data.get('created_at'), datetime):
        data['created_at'] = data['created_at'].isoformat()
    if isinstance(data.get('updated_at'), datetime):
        data['updated_at'] = data['updated_at'].isoformat()
    return data

def parse_from_mongo(item):
    if isinstance(item.get('created_at'), str):
        item['created_at'] = datetime.fromisoformat(item['created_at'].replace('Z', '+00:00'))
    if isinstance(item.get('updated_at'), str):
        item['updated_at'] = datetime.fromisoformat(item['updated_at'].replace('Z', '+00:00'))
    return item

# Authentication Routes
@api_router.post("/auth/signup", response_model=Token)
async def signup(user_data: UserCreate):
    # Check if user already exists
    existing_user = await db.users.find_one({"email": user_data.email})
    if existing_user:
        raise HTTPException(status_code=400, detail="Email already registered")
    
    # Hash password
    hashed_password = hash_password(user_data.password)
    
    # Create user
    user = User(
        name=user_data.name,
        email=user_data.email,
        address=user_data.address,
        role=user_data.role
    )
    
    user_dict = prepare_for_mongo(user.dict())
    user_dict['password_hash'] = hashed_password
    
    await db.users.insert_one(user_dict)
    
    # Create token
    token = create_access_token({"user_id": user.id, "email": user.email, "role": user.role})
    
    return Token(access_token=token, token_type="bearer", user=user)

@api_router.post("/auth/login", response_model=Token)
async def login(login_data: UserLogin):
    # Find user
    user_data = await db.users.find_one({"email": login_data.email})
    if not user_data:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    
    # Verify password
    if not verify_password(login_data.password, user_data['password_hash']):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    
    user_data = parse_from_mongo(user_data)
    user = User(**{k: v for k, v in user_data.items() if k != 'password_hash'})
    
    # Create token
    token = create_access_token({"user_id": user.id, "email": user.email, "role": user.role})
    
    return Token(access_token=token, token_type="bearer", user=user)

@api_router.get("/auth/me", response_model=User)
async def get_me(current_user: User = Depends(get_current_user)):
    return current_user

# User Routes
@api_router.put("/users/update-password")
async def update_password(
    password_data: dict,
    current_user: User = Depends(get_current_user)
):
    new_password = password_data.get("new_password")
    if not new_password or len(new_password) < 8 or len(new_password) > 16:
        raise HTTPException(status_code=400, detail="Invalid password format")
    
    hashed_password = hash_password(new_password)
    await db.users.update_one(
        {"id": current_user.id},
        {"$set": {"password_hash": hashed_password}}
    )
    
    return {"message": "Password updated successfully"}

# Admin Routes
@api_router.get("/admin/dashboard", response_model=DashboardStats)
async def get_dashboard_stats(admin_user: User = Depends(get_admin_user)):
    total_users = await db.users.count_documents({})
    total_stores = await db.stores.count_documents({})
    total_ratings = await db.ratings.count_documents({})
    
    return DashboardStats(
        total_users=total_users,
        total_stores=total_stores,
        total_ratings=total_ratings
    )

@api_router.post("/admin/users", response_model=User)
async def create_user_by_admin(
    user_data: UserCreate,
    admin_user: User = Depends(get_admin_user)
):
    # Check if user already exists
    existing_user = await db.users.find_one({"email": user_data.email})
    if existing_user:
        raise HTTPException(status_code=400, detail="Email already registered")
    
    # Hash password
    hashed_password = hash_password(user_data.password)
    
    # Create user
    user = User(
        name=user_data.name,
        email=user_data.email,
        address=user_data.address,
        role=user_data.role
    )
    
    user_dict = prepare_for_mongo(user.dict())
    user_dict['password_hash'] = hashed_password
    
    await db.users.insert_one(user_dict)
    
    return user

@api_router.get("/admin/users", response_model=List[User])
async def get_all_users(admin_user: User = Depends(get_admin_user)):
    users_data = await db.users.find({}).to_list(1000)
    users = []
    for user_data in users_data:
        user_data = parse_from_mongo(user_data)
        users.append(User(**{k: v for k, v in user_data.items() if k != 'password_hash'}))
    return users

@api_router.post("/admin/stores", response_model=Store)
async def create_store(
    store_data: StoreCreate,
    admin_user: User = Depends(get_admin_user)
):
    # Verify owner exists and is store owner role
    owner = await db.users.find_one({"id": store_data.owner_id})
    if not owner:
        raise HTTPException(status_code=400, detail="Store owner not found")
    
    # Update user role to store owner if not already
    if owner['role'] != UserRole.STORE_OWNER:
        await db.users.update_one(
            {"id": store_data.owner_id},
            {"$set": {"role": UserRole.STORE_OWNER}}
        )
    
    store = Store(
        name=store_data.name,
        email=store_data.email,
        address=store_data.address,
        owner_id=store_data.owner_id
    )
    
    store_dict = prepare_for_mongo(store.dict())
    await db.stores.insert_one(store_dict)
    
    return store

@api_router.get("/admin/stores", response_model=List[Store])
async def get_all_stores_admin(admin_user: User = Depends(get_admin_user)):
    stores_data = await db.stores.find({}).to_list(1000)
    stores = []
    for store_data in stores_data:
        store_data = parse_from_mongo(store_data)
        stores.append(Store(**store_data))
    return stores

# Store Routes (for normal users)
@api_router.get("/stores", response_model=List[dict])
async def get_stores(current_user: User = Depends(get_current_user)):
    stores_data = await db.stores.find({}).to_list(1000)
    result = []
    
    for store_data in stores_data:
        store_data = parse_from_mongo(store_data)
        store = Store(**store_data)
        
        # Get user's rating for this store
        user_rating = await db.ratings.find_one({
            "user_id": current_user.id,
            "store_id": store.id
        })
        
        result.append({
            "id": store.id,
            "name": store.name,
            "address": store.address,
            "average_rating": store.average_rating,
            "total_ratings": store.total_ratings,
            "user_rating": user_rating["rating"] if user_rating else None
        })
    
    return result

# Rating Routes
@api_router.post("/ratings", response_model=Rating)
async def submit_rating(
    rating_data: RatingSubmit,
    current_user: User = Depends(get_current_user)
):
    # Check if store exists
    store = await db.stores.find_one({"id": rating_data.store_id})
    if not store:
        raise HTTPException(status_code=404, detail="Store not found")
    
    # Check if user already rated this store
    existing_rating = await db.ratings.find_one({
        "user_id": current_user.id,
        "store_id": rating_data.store_id
    })
    
    if existing_rating:
        # Update existing rating
        await db.ratings.update_one(
            {"id": existing_rating["id"]},
            {
                "$set": {
                    "rating": rating_data.rating,
                    "updated_at": datetime.now(timezone.utc).isoformat()
                }
            }
        )
        rating = Rating(
            id=existing_rating["id"],
            user_id=current_user.id,
            store_id=rating_data.store_id,
            rating=rating_data.rating
        )
    else:
        # Create new rating
        rating = Rating(
            user_id=current_user.id,
            store_id=rating_data.store_id,
            rating=rating_data.rating
        )
        
        rating_dict = prepare_for_mongo(rating.dict())
        await db.ratings.insert_one(rating_dict)
    
    # Update store average rating
    await update_store_rating(rating_data.store_id)
    
    return rating

async def update_store_rating(store_id: str):
    # Calculate new average rating
    ratings = await db.ratings.find({"store_id": store_id}).to_list(1000)
    if ratings:
        total_rating = sum(r["rating"] for r in ratings)
        average_rating = total_rating / len(ratings)
        total_ratings = len(ratings)
    else:
        average_rating = 0.0
        total_ratings = 0
    
    await db.stores.update_one(
        {"id": store_id},
        {
            "$set": {
                "average_rating": round(average_rating, 2),
                "total_ratings": total_ratings
            }
        }
    )

# Store Owner Routes
@api_router.get("/store-owner/dashboard")
async def get_store_owner_dashboard(current_user: User = Depends(get_store_owner)):
    # Get store owned by current user
    store = await db.stores.find_one({"owner_id": current_user.id})
    if not store:
        raise HTTPException(status_code=404, detail="No store found for this owner")
    
    # Get ratings for this store
    ratings_data = await db.ratings.find({"store_id": store["id"]}).to_list(1000)
    
    # Get user details for each rating
    user_ratings = []
    for rating_data in ratings_data:
        user = await db.users.find_one({"id": rating_data["user_id"]})
        if user:
            user_ratings.append({
                "user_name": user["name"],
                "user_email": user["email"],
                "rating": rating_data["rating"],
                "created_at": rating_data["created_at"]
            })
    
    # Parse store data to remove MongoDB ObjectId issues
    store_data = parse_from_mongo(store)
    store_obj = Store(**store_data)
    
    return {
        "store": store_obj.dict(),
        "average_rating": store["average_rating"],
        "total_ratings": store["total_ratings"],
        "user_ratings": user_ratings
    }

# Initialize default admin user
@api_router.post("/admin/init")
async def initialize_admin():
    # Check if admin already exists
    admin_exists = await db.users.find_one({"role": UserRole.ADMIN})
    if admin_exists:
        return {"message": "Admin user already exists"}
    
    # Create default admin
    admin_user = User(
        name="System Administrator Account",
        email="admin@storerating.com",
        address="123 Admin Street, Admin City, Admin State 12345",
        role=UserRole.ADMIN
    )
    
    admin_dict = prepare_for_mongo(admin_user.dict())
    admin_dict['password_hash'] = hash_password("Admin123!")
    
    await db.users.insert_one(admin_dict)
    
    return {"message": "Default admin user created", "email": "admin@storerating.com", "password": "Admin123!"}

# Health check
@api_router.get("/health")
async def health_check():
    return {"status": "healthy", "timestamp": datetime.now(timezone.utc)}

# Include the router in the main app
app.include_router(api_router)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get('CORS_ORIGINS', '*').split(','),
    allow_methods=["*"],
    allow_headers=["*"],
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()