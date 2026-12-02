-- =============================================================================
-- NordTransit Logistics (NTL) — Base métier WMS de démonstration (MSPR TPRE511)
-- Exécuté sur WMS-DB (192.168.10.21) lors de l'initialisation de la maquette ESXi
-- =============================================================================

CREATE DATABASE IF NOT EXISTS `ntl_wms`
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE `ntl_wms`;

-- 1. Sites & Entrepôts NTL (Annexe A)
CREATE TABLE IF NOT EXISTS `entrepots` (
    `id` INT AUTO_INCREMENT PRIMARY KEY,
    `code` VARCHAR(10) NOT NULL UNIQUE,
    `nom` VARCHAR(100) NOT NULL,
    `ville` VARCHAR(80) NOT NULL,
    `sous_reseau` VARCHAR(20) NOT NULL,
    `statut` ENUM('ACTIF', 'SAISONNIER', 'MAINTENANCE') DEFAULT 'ACTIF'
);

-- 2. Transporteurs partenaires (flux EDI)
CREATE TABLE IF NOT EXISTS `transporteurs` (
    `id` INT AUTO_INCREMENT PRIMARY KEY,
    `nom` VARCHAR(100) NOT NULL,
    `code_edi` VARCHAR(20) NOT NULL UNIQUE,
    `contact_email` VARCHAR(120) NOT NULL
);

-- 3. Produits stockés en entrepôt
CREATE TABLE IF NOT EXISTS `produits` (
    `id` INT AUTO_INCREMENT PRIMARY KEY,
    `sku` VARCHAR(30) NOT NULL UNIQUE,
    `libelle` VARCHAR(150) NOT NULL,
    `categorie` VARCHAR(60) NOT NULL,
    `poids_kg` DECIMAL(8,2) NOT NULL
);

-- 4. Stocks temps réel par entrepôt
CREATE TABLE IF NOT EXISTS `stocks` (
    `id` INT AUTO_INCREMENT PRIMARY KEY,
    `entrepot_id` INT NOT NULL,
    `produit_id` INT NOT NULL,
    `quantite` INT NOT NULL DEFAULT 0,
    `emplacement_quai` VARCHAR(20) NOT NULL,
    `maj_le` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT `fk_stocks_entrepot` FOREIGN KEY (`entrepot_id`) REFERENCES `entrepots`(`id`),
    CONSTRAINT `fk_stocks_produit` FOREIGN KEY (`produit_id`) REFERENCES `produits`(`id`)
);

-- 5. Expéditions quotidiennes (réception 5h30 -> expédition 18h30)
CREATE TABLE IF NOT EXISTS `expeditions` (
    `id` INT AUTO_INCREMENT PRIMARY KEY,
    `reference` VARCHAR(30) NOT NULL UNIQUE,
    `entrepot_id` INT NOT NULL,
    `transporteur_id` INT NOT NULL,
    `nb_palettes` INT NOT NULL,
    `statut` ENUM('EN_PREPARATION', 'ETIQUETE', 'EXPEDIE', 'ANOMALIE_EDI') NOT NULL DEFAULT 'EN_PREPARATION',
    `cree_le` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT `fk_exp_entrepot` FOREIGN KEY (`entrepot_id`) REFERENCES `entrepots`(`id`),
    CONSTRAINT `fk_exp_transporteur` FOREIGN KEY (`transporteur_id`) REFERENCES `transporteurs`(`id`)
);

-- Jeu de données réaliste NTL
INSERT IGNORE INTO `entrepots` (`code`, `nom`, `ville`, `sous_reseau`, `statut`) VALUES
    ('HQ',  'Siège social Lille',      'Lille',        '192.168.10.0/24', 'ACTIF'),
    ('WH1', 'Entrepôt Lens',           'Lens',         '192.168.20.0/24', 'ACTIF'),
    ('WH2', 'Entrepôt Valenciennes',   'Valenciennes', '192.168.30.0/24', 'ACTIF'),
    ('WH3', 'Entrepôt Arras',          'Arras',        '192.168.40.0/24', 'ACTIF'),
    ('CDK', 'Cross-Dock Saisonnier',   'Hauts-de-Fr.', '192.168.50.0/24', 'SAISONNIER');

INSERT IGNORE INTO `transporteurs` (`nom`, `code_edi`, `contact_email`) VALUES
    ('NordExpress Freight',  'EDI-NEF-01', 'edi@nordexpress.example'),
    ('TransHauts Logistics', 'EDI-THL-02', 'flux@transhauts.example'),
    ('EuroPallet Express',   'EDI-EPE-03', 'dispatch@europallet.example');

INSERT IGNORE INTO `produits` (`sku`, `libelle`, `categorie`, `poids_kg`) VALUES
    ('NTL-PAL-001', 'Lot électroménager compact (palette Europe)', 'E-commerce',  320.50),
    ('NTL-PAL-002', 'Cartons textile collection hiver',            'Textile',     185.00),
    ('NTL-PAL-003', 'Pièces détachées industrielles',              'Industrie',   490.00),
    ('NTL-PAL-004', 'Consommables étiquetage thermique',           'Fournitures',  45.20);

INSERT INTO `stocks` (`entrepot_id`, `produit_id`, `quantite`, `emplacement_quai`)
SELECT e.id, p.id, v.qte, v.quai
FROM (
    SELECT 'WH1' AS code, 'NTL-PAL-001' AS sku, 140 AS qte, 'Q1-A04' AS quai
    UNION ALL SELECT 'WH1', 'NTL-PAL-002', 310, 'Q1-B12'
    UNION ALL SELECT 'WH2', 'NTL-PAL-003',  85, 'Q2-C01'
    UNION ALL SELECT 'WH3', 'NTL-PAL-004', 520, 'Q3-A02'
    UNION ALL SELECT 'CDK', 'NTL-PAL-001',  60, 'CDK-Z1'
) v
JOIN `entrepots` e ON e.code = v.code
JOIN `produits`  p ON p.sku  = v.sku
WHERE NOT EXISTS (SELECT 1 FROM `stocks` LIMIT 1);

INSERT IGNORE INTO `expeditions` (`reference`, `entrepot_id`, `transporteur_id`, `nb_palettes`, `statut`)
SELECT v.ref, e.id, t.id, v.pal, v.st
FROM (
    SELECT 'EXP-2026-1001' AS ref, 'WH1' AS code, 'EDI-NEF-01' AS edi, 12 AS pal, 'EXPEDIE'        AS st
    UNION ALL SELECT 'EXP-2026-1002', 'WH2', 'EDI-THL-02',  8, 'ETIQUETE'
    UNION ALL SELECT 'EXP-2026-1003', 'WH3', 'EDI-EPE-03', 18, 'EN_PREPARATION'
    UNION ALL SELECT 'EXP-2026-1004', 'CDK', 'EDI-NEF-01', 24, 'EXPEDIE'
    UNION ALL SELECT 'EXP-2026-1005', 'WH1', 'EDI-THL-02',  6, 'ANOMALIE_EDI'
) v
JOIN `entrepots`     e ON e.code     = v.code
JOIN `transporteurs` t ON t.code_edi = v.edi;
