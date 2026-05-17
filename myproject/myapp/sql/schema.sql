-- ═══════════════════════════════════════════════════════════════
-- XeusAI Multi-Tenant Schema Migration
-- Run once on first deployment
-- ═══════════════════════════════════════════════════════════════

-- 1. Subscription Plans
CREATE TABLE IF NOT EXISTS plans (
    id           INT AUTO_INCREMENT PRIMARY KEY,
    name_ar      VARCHAR(100) NOT NULL,
    name_en      VARCHAR(100) NOT NULL,
    price_monthly  DECIMAL(10,2) NOT NULL DEFAULT 0,
    price_yearly   DECIMAL(10,2) NOT NULL DEFAULT 0,
    max_products   INT NOT NULL DEFAULT 50,
    features_json  TEXT,
    sort_order     INT DEFAULT 0,
    is_active      TINYINT(1) DEFAULT 1,
    created_at     DATETIME DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 2. Customer Users
CREATE TABLE IF NOT EXISTS users (
    id                  INT AUTO_INCREMENT PRIMARY KEY,
    username            VARCHAR(100) NOT NULL,
    email               VARCHAR(255) NOT NULL,
    password_hash       VARCHAR(64) NOT NULL,
    plan_id             INT,
    subscription_status ENUM('active','expired','cancelled','pending','trial') DEFAULT 'pending',
    subscription_start  DATETIME,
    subscription_end    DATETIME,
    billing_cycle       ENUM('monthly','yearly') DEFAULT 'monthly',
    created_at          DATETIME DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY unique_username (username),
    UNIQUE KEY unique_email    (email),
    INDEX idx_status (subscription_status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 3. Payment / Subscription Records
CREATE TABLE IF NOT EXISTS subscriptions (
    id                  INT AUTO_INCREMENT PRIMARY KEY,
    user_id             INT NOT NULL,
    plan_id             INT NOT NULL,
    payment_method      VARCHAR(50) DEFAULT 'card',
    amount              DECIMAL(10,2) NOT NULL,
    currency            VARCHAR(10) DEFAULT 'SAR',
    status              ENUM('pending','paid','failed','refunded') DEFAULT 'pending',
    moyasar_payment_id  VARCHAR(255),
    billing_cycle       ENUM('monthly','yearly') DEFAULT 'monthly',
    started_at          DATETIME,
    expires_at          DATETIME,
    created_at          DATETIME DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_user   (user_id),
    INDEX idx_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 4. Add user_id to products (idempotent: ignore error if already exists)
ALTER TABLE products ADD COLUMN IF NOT EXISTS user_id INT NOT NULL DEFAULT 0 AFTER id;
ALTER TABLE products ADD INDEX IF NOT EXISTS idx_products_user (user_id);

-- 5. Seed default plans
INSERT IGNORE INTO plans (id, name_ar, name_en, price_monthly, price_yearly, max_products, features_json, sort_order)
VALUES
  (1, 'البرونزية', 'Bronze', 99.00,  990.00,  20, '["20 منتج","دعم أساسي","تجربة الذكاء الاصطناعي"]', 1),
  (2, 'الفضية',    'Silver', 199.00, 1990.00, 35, '["35 منتج","دعم متقدم","تجربة الذكاء الاصطناعي","إحصائيات"]', 2),
  (3, 'الماسية',   'Diamond',349.00, 3490.00, 50, '["50 منتج","دعم VIP","تجربة الذكاء الاصطناعي","إحصائيات","أولوية المعالجة"]', 3);
