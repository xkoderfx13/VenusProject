#!/bin/bash
# ═══════════════════════════════════════════════════════════════════════════════
#  Fashion App — Dokploy Setup Script (Hostinger VPS / Ubuntu)
#  تشغيل مرة واحدة فقط كـ root على السيرفر:
#  curl -sSL https://raw.githubusercontent.com/.../deploy.sh | sudo bash
#  أو:  sudo bash /path/to/deploy.sh
# ═══════════════════════════════════════════════════════════════════════════════
set -euo pipefail

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; CYAN='\033[0;36m'; NC='\033[0m'
info()    { echo -e "${GREEN}[✓]${NC} $1"; }
warn()    { echo -e "${YELLOW}[!]${NC} $1"; }
section() { echo -e "\n${CYAN}══ $1 ══${NC}"; }

[[ $EUID -ne 0 ]] && echo -e "${RED}[✗]${NC} شغّل كـ root: sudo bash deploy.sh" && exit 1

SERVER_IP=$(hostname -I | awk '{print $1}')

# ── 1. تثبيت Dokploy ─────────────────────────────────────────────────────────
section "تثبيت Dokploy (يثبّت Docker تلقائياً)"
if command -v dokploy &>/dev/null; then
    info "Dokploy مثبّت مسبقاً"
else
    curl -sSL https://dokploy.com/install.sh | sh
    info "تم تثبيت Dokploy"
fi

# ── 2. التحقق من Docker ───────────────────────────────────────────────────────
section "التحقق من Docker"
docker --version && info "Docker يعمل" || { warn "Docker غير مثبّت — أعد تشغيل السكريبت"; exit 1; }

# ── 3. فتح المنافذ المطلوبة ───────────────────────────────────────────────────
section "إعداد جدار الحماية"
if command -v ufw &>/dev/null; then
    ufw allow 80/tcp   2>/dev/null || true
    ufw allow 443/tcp  2>/dev/null || true
    ufw allow 3000/tcp 2>/dev/null || true   # Dokploy UI
    info "تم فتح المنافذ 80, 443, 3000"
else
    warn "ufw غير موجود — تأكد من فتح المنافذ 80, 443, 3000 يدوياً"
fi

# ── Done ──────────────────────────────────────────────────────────────────────
echo ""
echo -e "${GREEN}══════════════════════════════════════════════════════════${NC}"
echo -e "${GREEN}  تم تثبيت Dokploy بنجاح!${NC}"
echo -e "${GREEN}══════════════════════════════════════════════════════════${NC}"
echo ""
echo -e "  ▶ افتح لوحة Dokploy على:  ${CYAN}http://${SERVER_IP}:3000${NC}"
echo ""
echo -e "${YELLOW}  الخطوات التالية داخل لوحة Dokploy:${NC}"
echo ""
echo "  1. أنشئ حساب Admin في أول فتح"
echo ""
echo "  2. أنشئ قاعدة بيانات MySQL:"
echo "     Projects → New Project → Create Service → MySQL"
echo "     احتفظ بـ: DB Host (اسم الـ service داخل Docker)"
echo ""
echo "  3. شغّل SQL لإنشاء الجداول:"
echo "     في خدمة MySQL → Terminal → انسخ محتوى deployment/create_tables.sql"
echo ""
echo "  4. أنشئ التطبيق:"
echo "     Projects → New Application → GitHub → اختر الـ repo"
echo "     Build Type: Dockerfile | Port: 8000"
echo ""
echo "  5. أضف متغيرات البيئة (Environment Variables):"
echo "     DEBUG=False"
echo "     SECRET_KEY=← مفتاح جديد من djecrety.ir"
echo "     ALLOWED_HOSTS=your-domain.com,srv1654331.hstgr.cloud"
echo "     CSRF_TRUSTED_ORIGINS=https://your-domain.com"
echo "     DB_NAME=fashion_db"
echo "     DB_USER=fashion_user"
echo "     DB_PASSWORD=كلمة-مرور-قوية"
echo "     DB_HOST=← اسم خدمة MySQL في Dokploy"
echo "     DB_PORT=3306"
echo "     SITE_URL=https://your-domain.com"
echo "     FASHN_API_KEY=fa-dkaqW57dux1T-IFSww8oaixlMUaVfH42TpiYv"
echo "     FASHN_BASE_URL=https://api.fashn.ai"
echo ""
echo "  6. أضف الدومين وفعّل SSL من تبويب Domains"
echo ""
echo "  7. Deploy!"
echo ""
