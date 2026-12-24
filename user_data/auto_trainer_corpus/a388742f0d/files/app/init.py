from flask import Flask
from app.config import Config
from app.db import init_db
from app.routes import tasks_bp

def create_app() -> Flask:
    app = Flask(__name__)
    app.config.from_object(Config)
    init_db(app.config["DATABASE_PATH"])
    app.register_blueprint(tasks_bp, url_prefix="/api")
    return app
