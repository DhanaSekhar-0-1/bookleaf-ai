"""
integrations/sheets_client.py
Syncs Airtable Leads data to Google Sheets for non-technical stakeholders.
Uses the same OAuth2 credentials as Gmail.

"""

from threading import Lock
from googleapiclient.discovery import build
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from loguru import logger
import os

from config import settings

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]

class SheetsClient:
    def __init__(self):
        self._service = None
        self._lock = Lock()

    def _get_service(self):
        if self._service:
            return self._service

        creds = None
        token_path = settings.gmail_token_path

        if os.path.exists(token_path):
            creds = Credentials.from_authorized_user_file(token_path, SCOPES)

        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())

        self._service = build("sheets", "v4", credentials=creds)
        return self._service

    def health_check(self) -> bool:
        if not settings.sheets_spreadsheet_id:
            return False
        try:
            self._get_service().spreadsheets().get(
                spreadsheetId=settings.sheets_spreadsheet_id
            ).execute()
            return True
        except Exception:
            return False


sheets = SheetsClient()