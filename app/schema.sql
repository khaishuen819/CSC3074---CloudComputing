-- CSC3074 Campus Lost & Found | Amazon RDS for MySQL 8.0.16+
-- Run once during setup with the database named by DB_NAME selected.
-- Re-running creates missing tables only. It does not migrate existing tables.
-- Create the first admin separately in Flask using a salted password hash.

CREATE TABLE IF NOT EXISTS users (
    id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    username VARCHAR(64) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    is_admin BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (id),
    CONSTRAINT uq_users_username UNIQUE (username),
    CONSTRAINT chk_users_admin CHECK (is_admin IN (0, 1))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Posting and searching do not require an account.
-- photo_key holds an application-generated S3 key such as items/<uuid>.jpg.
-- Generate a fresh five-minute presigned URL when displaying the photo.
CREATE TABLE IF NOT EXISTS items (
    id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    item_type VARCHAR(5) NOT NULL,
    title VARCHAR(150) NOT NULL,
    description TEXT NOT NULL,
    location VARCHAR(150) NOT NULL,
    photo_key VARCHAR(255) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    claimed_by INT UNSIGNED DEFAULT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_items_photo_key UNIQUE (photo_key),
    CONSTRAINT chk_items_type CHECK (item_type IN ('lost', 'found')),
    CONSTRAINT chk_items_title CHECK (CHAR_LENGTH(TRIM(title)) > 0),
    CONSTRAINT chk_items_location CHECK (CHAR_LENGTH(TRIM(location)) > 0),
    CONSTRAINT chk_items_photo CHECK (photo_key LIKE 'items/_%'),
    CONSTRAINT fk_items_admin FOREIGN KEY (claimed_by) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- claimed_by is the admin who confirmed the return, not the item's owner.
-- NULL means open. A user ID means claimed. No separate status can go stale.
-- Flask must verify the signed-in user's is_admin flag before updating.
-- Use a parameterised update with WHERE id = %s AND claimed_by IS NULL.
