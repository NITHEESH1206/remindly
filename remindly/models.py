from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from datetime import datetime

db = SQLAlchemy()

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True)
    phone = db.Column(db.String(20), unique=True)
    password = db.Column(db.String(200))
    plan = db.Column(db.String(20), default="free")
    reminders_used = db.Column(db.Integer, default=0)
    subscription_expiry = db.Column(db.DateTime, nullable=True)
