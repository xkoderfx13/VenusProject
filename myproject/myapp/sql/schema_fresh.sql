-- ══════════════════════════════════════════════════════════════════════
--  XeusAI SaaS — Fresh Database Schema
--  Run once on a new MySQL database: XeusAI
--  Usage: mysql -u root -p XeusAI < schema_fresh.sql
-- ══════════════════════════════════════════════════════════════════════

SET NAMES utf8mb4;
SET time_zone = '+03:00';

-- ── Drop & recreate tables in safe order ──────────────────────────────
DROP TABLE IF EXISTS subscriptions;
DROP TABLE IF EXISTS tryon_cache;
DROP TABLE IF EXISTS products;
DROP TABLE IF EXISTS users;
DROP TABLE IF EXISTS plans;
DROP TABLE IF EXISTS django_session;

-- ── 1. Plans ──────────────────────────────────────────────────────────
CREATE TABLE plans (
    id             INT AUTO_INCREMENT PRIMARY KEY,
    name_ar        VARCHAR(100)   NOT NULL,
    name_en        VARCHAR(100)   NOT NULL,
    price_monthly  DECIMAL(10,2)  NOT NULL DEFAULT 0,
    price_yearly   DECIMAL(10,2)  NOT NULL DEFAULT 0,
    max_products   INT            NOT NULL DEFAULT 20,
    features_json  TEXT,
    sort_order     INT            DEFAULT 0,
    is_active      TINYINT(1)     DEFAULT 1,
    created_at     DATETIME       DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ── 2. Users (tenants) ────────────────────────────────────────────────
CREATE TABLE users (
    id                  INT AUTO_INCREMENT PRIMARY KEY,
    username            VARCHAR(100)  NOT NULL,
    email               VARCHAR(255)  NOT NULL,
    password_hash       VARCHAR(64)   NOT NULL,
    plan_id             INT,
    subscription_status ENUM('active','expired','cancelled','pending','trial') DEFAULT 'pending',
    subscription_start  DATETIME,
    subscription_end    DATETIME,
    billing_cycle       ENUM('monthly','yearly') DEFAULT 'monthly',
    created_at          DATETIME DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY unique_username (username),
    UNIQUE KEY unique_email    (email),
    INDEX idx_status (subscription_status),
    CONSTRAINT fk_user_plan FOREIGN KEY (plan_id) REFERENCES plans(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ── 3. Products (multi-tenant by user_id) ─────────────────────────────
CREATE TABLE products (
    id               INT AUTO_INCREMENT PRIMARY KEY,
    user_id          INT            NOT NULL DEFAULT 0,
    barcode          VARCHAR(50)    NOT NULL,
    name             VARCHAR(255)   NOT NULL,
    name_en          VARCHAR(255),
    price            DECIMAL(10,2)  DEFAULT 0,
    description      TEXT,
    description_en   TEXT,
    image_url        VARCHAR(1000),
    front_image      VARCHAR(1000),
    back_image       VARCHAR(1000),
    category         VARCHAR(100)   DEFAULT 'tops',
    product_code     VARCHAR(100),
    type_gender      VARCHAR(50),
    is_children      TINYINT(1)     DEFAULT 0,
    video_male       VARCHAR(1000),
    video_female     VARCHAR(1000),
    video_children   VARCHAR(1000),
    created_at       DATETIME       DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY unique_barcode_user (barcode, user_id),
    INDEX idx_products_user (user_id),
    CONSTRAINT fk_product_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ── 4. Subscriptions / Payment records ───────────────────────────────
CREATE TABLE subscriptions (
    id                  INT AUTO_INCREMENT PRIMARY KEY,
    user_id             INT            NOT NULL,
    plan_id             INT            NOT NULL,
    payment_method      VARCHAR(50)    DEFAULT 'card',
    amount              DECIMAL(10,2)  NOT NULL,
    currency            VARCHAR(10)    DEFAULT 'SAR',
    status              ENUM('pending','paid','failed','refunded') DEFAULT 'pending',
    moyasar_payment_id  VARCHAR(255),
    billing_cycle       ENUM('monthly','yearly') DEFAULT 'monthly',
    started_at          DATETIME,
    expires_at          DATETIME,
    created_at          DATETIME DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_sub_user   (user_id),
    INDEX idx_sub_status (status),
    CONSTRAINT fk_sub_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    CONSTRAINT fk_sub_plan FOREIGN KEY (plan_id) REFERENCES plans(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ── 5. Try-on result cache ────────────────────────────────────────────
CREATE TABLE tryon_cache (
    id         INT AUTO_INCREMENT PRIMARY KEY,
    product_id INT           NOT NULL,
    model_id   INT           NOT NULL,
    result_url VARCHAR(1000) NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_product_model (product_id, model_id),
    UNIQUE KEY unique_combo (product_id, model_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ── 6. Django sessions ────────────────────────────────────────────────
CREATE TABLE django_session (
    session_key  VARCHAR(40)  NOT NULL PRIMARY KEY,
    session_data LONGTEXT     NOT NULL,
    expire_date  DATETIME(6)  NOT NULL,
    INDEX idx_expire (expire_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ══════════════════════════════════════════════════════════════════════
--  Seed Data — Plans
-- ══════════════════════════════════════════════════════════════════════
INSERT INTO plans (name_ar, name_en, price_monthly, price_yearly, max_products, features_json, sort_order) VALUES
('البرونزية', 'Bronze',  99,  990,  20, '["20 منتج","دعم أساسي","تجربة الذكاء الاصطناعي","بحث الباركود"]', 1),
('الفضية',    'Silver', 199, 1990,  35, '["35 منتج","دعم متقدم","تجربة الذكاء الاصطناعي","إحصائيات","أولوية في المعالجة"]', 2),
('الماسية',   'Diamond',349, 3490,  50, '["50 منتج","دعم VIP على مدار الساعة","تجربة الذكاء الاصطناعي","إحصائيات متقدمة","أولوية قصوى في المعالجة"]', 3);

-- ══════════════════════════════════════════════════════════════════════
--  Seed Data — Test account (LOCAL ONLY — DELETE BEFORE PRODUCTION)
--  Username: teststore
--  Password: Test@1234  (SHA-256: hashed below)
-- ══════════════════════════════════════════════════════════════════════
-- Test account: username=teststore  password=Test@1234
INSERT INTO users (username, email, password_hash, plan_id, subscription_status, subscription_start, subscription_end, billing_cycle)
VALUES (
    'teststore',
    'test@XeusAI.local',
    '849f1575ccfbf3a4d6cf00e6c5641b7fd4da2ed3e212c2d79ba9161a5a432ff0',
    2,
    'active',
    NOW(),
    DATE_ADD(NOW(), INTERVAL 1 YEAR),
    'yearly'
);

-- ── OR register via the web UI: http://127.0.0.1:8000/register/ → use /payment/dummy/ ──
