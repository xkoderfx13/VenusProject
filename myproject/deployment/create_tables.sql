-- Run this ONCE on the production MySQL database after creating the DB.
-- Command: mysql -u fashion_user -p fashion_db < create_tables.sql

CREATE TABLE IF NOT EXISTS products (
    id           INT AUTO_INCREMENT PRIMARY KEY,
    barcode      VARCHAR(255) UNIQUE NOT NULL,
    name         VARCHAR(500) NOT NULL,
    name_en      VARCHAR(500),
    price        DECIMAL(10,2),
    description  TEXT,
    description_en TEXT,
    image_url    VARCHAR(1000),
    category     VARCHAR(100),
    product_code VARCHAR(100),
    type_gender  VARCHAR(50),
    is_children  TINYINT(1) DEFAULT 0,
    video_male   VARCHAR(1000),
    video_female VARCHAR(1000),
    video_children VARCHAR(1000),
    created_at   DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at   DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS tryon_models (
    id            INT AUTO_INCREMENT PRIMARY KEY,
    image_url     VARCHAR(1000) NOT NULL,
    gender        VARCHAR(50)   NOT NULL,
    is_active     TINYINT(1)    DEFAULT 1,
    clothing_state VARCHAR(50)  DEFAULT 'bare',
    created_at    DATETIME      DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_active (is_active)
) ENGINE=InnoDB CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS tryon_cache (
    id         INT AUTO_INCREMENT PRIMARY KEY,
    product_id INT NOT NULL,
    model_id   INT NOT NULL,
    result_url VARCHAR(1000),
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY unique_combo (product_id, model_id),
    INDEX idx_product_model (product_id, model_id)
) ENGINE=InnoDB CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS admin_users (
    id       INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(255) UNIQUE NOT NULL,
    password VARCHAR(64)  NOT NULL
) ENGINE=InnoDB CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
