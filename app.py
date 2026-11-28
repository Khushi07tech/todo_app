# Import from flask, dotenv, and supabase
import os
from dotenv import load_dotenv
from flask import Flask, redirect, render_template, request
from supabase import Client, create_client

load_dotenv()

# Configure flask application
app = Flask(__name__)

# Configure the environment
url: str = os.environ.get("SUPABASE_URL")
key: str = os.environ.get("SUPABASE_KEY")
supabase: Client = create_client(url, key)