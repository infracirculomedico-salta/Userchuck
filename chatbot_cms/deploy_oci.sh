#!/usr/bin/env bash
# Despliegue / Actualización del Chatbot Institucional Django en OCI (/opt/userchuck)
set -euo pipefail

BASE_DIR="/opt/userchuck"
BOT_DIR="${BASE_DIR}/chatbot_cms"
VENV_PIP="${BASE_DIR}/venv311/bin/pip"
VENV_PY="${BASE_DIR}/venv311/bin/python"

echo "====================================================================="
echo "  DESPLIEGUE CHATBOT WHATSAPP (DJANGO) — CÍRCULO MÉDICO DE SALTA"
echo "====================================================================="

cd "${BASE_DIR}"

echo "[1/5] Instalando/actualizando dependencias Python en venv311..."
"${VENV_PIP}" install -r "${BOT_DIR}/requirements.txt"

echo "[2/5] Ejecutando migraciones de Django..."
cd "${BOT_DIR}"
"${VENV_PY}" manage.py migrate --noinput

echo "[3/5] Recolectando archivos estáticos (HTML/CSS/JS)..."
"${VENV_PY}" manage.py collectstatic --noinput

echo "[4/5] Cargando datos iniciales (usuarios, socios CSV, contenidos y obras sociales)..."
"${VENV_PY}" manage.py seed_cms_data

echo "[5/5] Instalando y reiniciando servicios systemd (cms-chatbot y cms-webhook)..."
sudo cp "${BOT_DIR}/cms-chatbot.service" /etc/systemd/system/cms-chatbot.service
sudo systemctl daemon-reload
sudo systemctl enable cms-chatbot
sudo systemctl restart cms-chatbot
sudo systemctl restart cms-webhook

echo ""
echo "====================================================================="
echo "  ✅ DESPLIEGUE COMPLETADO"
echo "====================================================================="
sudo systemctl status cms-chatbot --no-pager -l | head -n 15
echo ""
echo "  Portal Chatbot: http://<IP-DE-TU-OCI>:8008/"
echo "  Usuario admin:  admin / admin123"
echo "  Paso siguiente: Ir a 'Seguridad & APIs', activar 'Lista Blanca',"
echo "                  cargar tu celular y tildar 'Activar envío REAL'."
echo "====================================================================="
