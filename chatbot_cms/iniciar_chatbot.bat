@echo off
title Chatbot Institucional WhatsApp — Círculo Médico de Salta (Django)
cd /d "%~dp0"
echo =====================================================================
echo   CHATBOT INSTITUCIONAL WHATSAPP — CIRCULO MEDICO DE SALTA (DJANGO)
echo =====================================================================
echo   URL Portal:  http://127.0.0.1:8008/
echo   Webhook:     http://127.0.0.1:8008/webhook
echo   Admin:       admin / admin123
echo   Operador:    operador / operador123
echo =====================================================================
".venv\Scripts\python.exe" manage.py runserver 127.0.0.1:8008
pause
