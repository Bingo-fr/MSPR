-- =============================================================================
-- NordTransit Logistics (NTL) — Base métier WMS (MariaDB / MySQL, MSPR TPRE511)
-- Exécuté sur WMS-DB (Ubuntu 20.04, MariaDB 10.3+ / MySQL 8.0+)
-- Schéma réel validé : 6 tables, 2 509 lignes de jeu d'essai (4 entrepôts,
-- 5 transporteurs, 200 produits, 800 lignes de stock, 500 commandes, 1000 lignes)
-- =============================================================================

DROP DATABASE IF EXISTS `wms`;
CREATE DATABASE `wms`
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE `wms`;

CREATE TABLE `entrepots` (
    `entrepot_id` INT AUTO_INCREMENT PRIMARY KEY,
    `code`        VARCHAR(10) NOT NULL UNIQUE,
    `nom`         VARCHAR(50) NOT NULL,
    `ville`       VARCHAR(50) NOT NULL
) ENGINE=InnoDB;

CREATE TABLE `transporteurs` (
    `transporteur_id` INT AUTO_INCREMENT PRIMARY KEY,
    `nom`             VARCHAR(60) NOT NULL,
    `code_edi`        VARCHAR(20) NOT NULL UNIQUE
) ENGINE=InnoDB;

CREATE TABLE `produits` (
    `produit_id`    INT AUTO_INCREMENT PRIMARY KEY,
    `sku`           VARCHAR(20) NOT NULL UNIQUE,
    `libelle`       VARCHAR(100) NOT NULL,
    `categorie`     VARCHAR(40) NOT NULL,
    `poids_kg`      DECIMAL(6,2) NOT NULL,
    `prix_unitaire` DECIMAL(8,2) NOT NULL
) ENGINE=InnoDB;

CREATE TABLE `stock` (
    `entrepot_id` INT NOT NULL,
    `produit_id`  INT NOT NULL,
    `quantite`    INT NOT NULL DEFAULT 0,
    `emplacement` VARCHAR(10),
    PRIMARY KEY (`entrepot_id`, `produit_id`),
    FOREIGN KEY (`entrepot_id`) REFERENCES `entrepots`(`entrepot_id`),
    FOREIGN KEY (`produit_id`)  REFERENCES `produits`(`produit_id`)
) ENGINE=InnoDB;

CREATE TABLE `commandes` (
    `commande_id`     INT AUTO_INCREMENT PRIMARY KEY,
    `entrepot_id`     INT NOT NULL,
    `transporteur_id` INT NOT NULL,
    `date_commande`   DATETIME NOT NULL,
    `statut`          ENUM('RECUE','EN_PREPARATION','EXPEDIEE','LIVREE') NOT NULL,
    FOREIGN KEY (`entrepot_id`)     REFERENCES `entrepots`(`entrepot_id`),
    FOREIGN KEY (`transporteur_id`) REFERENCES `transporteurs`(`transporteur_id`)
) ENGINE=InnoDB;

CREATE TABLE `lignes_commande` (
    `ligne_id`    INT AUTO_INCREMENT PRIMARY KEY,
    `commande_id` INT NOT NULL,
    `produit_id`  INT NOT NULL,
    `quantite`    INT NOT NULL,
    FOREIGN KEY (`commande_id`) REFERENCES `commandes`(`commande_id`),
    FOREIGN KEY (`produit_id`)  REFERENCES `produits`(`produit_id`)
) ENGINE=InnoDB;

-- 1. Sites & entrepôts NTL (4 lignes)
INSERT INTO `entrepots` (`code`, `nom`, `ville`) VALUES
    ('WH1', 'Entrepot WH1',          'Lens'),
    ('WH2', 'Entrepot WH2',          'Valenciennes'),
    ('WH3', 'Entrepot WH3',          'Arras'),
    ('CDK', 'Cross-dock saisonnier', 'Lille');

-- 2. Transporteurs partenaires EDI (5 lignes)
INSERT INTO `transporteurs` (`nom`, `code_edi`) VALUES
    ('TransNord Express',    'TNE001'),
    ('Hauts-de-France Fret', 'HDF002'),
    ('EuroRoute',            'EUR003'),
    ('Colis Rapide 59',      'CR5904'),
    ('LogiPartner',          'LGP005');

-- Tables temporaires d'aide (nombres de 1 à 1000)
CREATE TABLE `_digits` (`d` INT);
INSERT INTO `_digits` VALUES (0),(1),(2),(3),(4),(5),(6),(7),(8),(9);
CREATE TABLE `_nums` AS
SELECT a.d + 10*b.d + 100*c.d + 1 AS n
FROM `_digits` a, `_digits` b, `_digits` c;

-- 3. Produits (200 lignes)
INSERT INTO `produits` (`sku`, `libelle`, `categorie`, `poids_kg`, `prix_unitaire`)
SELECT
    CONCAT('SKU-', LPAD(n, 5, '0')),
    CONCAT('Produit ', n),
    ELT(1 + MOD(n, 5), 'Electromenager', 'Textile', 'Jouets', 'Alimentaire sec', 'Bricolage'),
    ROUND(0.2 + MOD(n * 7, 300) / 10, 2),
    ROUND(2 + MOD(n * 13, 4000) / 10, 2)
FROM `_nums` WHERE n <= 200;

-- 4. Stock (4 x 200 = 800 lignes)
INSERT INTO `stock` (`entrepot_id`, `produit_id`, `quantite`, `emplacement`)
SELECT
    e.entrepot_id,
    p.produit_id,
    MOD(p.produit_id * e.entrepot_id * 17, 500),
    CONCAT(CHAR(65 + MOD(p.produit_id, 6)), '-', LPAD(MOD(p.produit_id, 40) + 1, 2, '0'))
FROM `entrepots` e CROSS JOIN `produits` p;

-- 5. Commandes (500 lignes)
INSERT INTO `commandes` (`entrepot_id`, `transporteur_id`, `date_commande`, `statut`)
SELECT
    1 + MOD(n, 4),
    1 + MOD(n, 5),
    DATE_SUB(NOW(), INTERVAL MOD(n * 37, 43200) MINUTE),
    ELT(1 + MOD(n, 4), 'RECUE', 'EN_PREPARATION', 'EXPEDIEE', 'LIVREE')
FROM `_nums` WHERE n <= 500;

-- 6. Lignes de commande (1000 lignes)
INSERT INTO `lignes_commande` (`commande_id`, `produit_id`, `quantite`)
SELECT
    1 + MOD(n, 500),
    1 + MOD(n * 7, 200),
    1 + MOD(n, 10)
FROM `_nums` WHERE n <= 1000;

DROP TABLE `_nums`;
DROP TABLE `_digits`;
