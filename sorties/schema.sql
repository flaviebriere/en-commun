-- =====================================================
-- CONFIGURATION
-- =====================================================

PRAGMA foreign_keys = ON;


-- =====================================================
-- TABLE UTILISATEUR
-- =====================================================

CREATE TABLE utilisateur (
    id_utilisateur INTEGER PRIMARY KEY AUTOINCREMENT,
    nom TEXT NOT NULL,
    prenom TEXT NOT NULL,
    email TEXT NOT NULL COLLATE NOCASE UNIQUE,
    mot_de_passe TEXT NOT NULL
);


-- =====================================================
-- TABLE EVENEMENT
-- =====================================================

CREATE TABLE evenement (
    id_evenement INTEGER PRIMARY KEY AUTOINCREMENT,
    nom TEXT NOT NULL,
    lien_invitation TEXT NOT NULL UNIQUE,

    statut_evenement TEXT NOT NULL DEFAULT 'EN_PREPARATION'
        CHECK (
            statut_evenement IN ('EN_PREPARATION', 'CONFIRME')
        ),

    -- Indique que la création initiale des propositions
    -- est terminée.
    creation_terminee INTEGER NOT NULL DEFAULT 0
        CHECK (creation_terminee IN (0, 1))
);


-- =====================================================
-- TABLE PARTICIPATION
-- =====================================================

CREATE TABLE participation (
    id_participation INTEGER PRIMARY KEY AUTOINCREMENT,

    id_utilisateur INTEGER NOT NULL,
    id_evenement INTEGER NOT NULL,

    role TEXT NOT NULL
        CHECK (role IN ('ORGANISATEUR', 'PARTICIPANT')),

    -- 0 : vote non validé
    -- 1 : vote explicitement validé
    vote_valide INTEGER NOT NULL DEFAULT 0
        CHECK (vote_valide IN (0, 1)),

    FOREIGN KEY (id_utilisateur)
        REFERENCES utilisateur(id_utilisateur),

    FOREIGN KEY (id_evenement)
        REFERENCES evenement(id_evenement)
        ON DELETE CASCADE,

    -- Un utilisateur ne peut participer qu'une fois
    -- au même événement.
    UNIQUE (id_utilisateur, id_evenement),

    -- Nécessaire pour la clé étrangère composite de choix.
    UNIQUE (id_participation, id_evenement)
);


-- Un seul organisateur maximum par événement.
CREATE UNIQUE INDEX unique_organisateur_par_evenement
ON participation(id_evenement)
WHERE role = 'ORGANISATEUR';


-- =====================================================
-- TABLE PROPOSITION
-- =====================================================

CREATE TABLE proposition (
    id_proposition INTEGER PRIMARY KEY AUTOINCREMENT,

    id_evenement INTEGER NOT NULL,

    type TEXT NOT NULL
        CHECK (type IN ('ACTIVITE', 'DATE', 'BUDGET')),

    libelle TEXT NOT NULL,

    -- Montant exprimé en centimes.
    montant_centimes INTEGER,

    devise TEXT,

    FOREIGN KEY (id_evenement)
        REFERENCES evenement(id_evenement)
        ON DELETE CASCADE,

    -- Nécessaire pour la clé étrangère composite de choix.
    UNIQUE (id_proposition, id_evenement),

    -- Les propositions BUDGET doivent avoir un montant
    -- et une devise. Les autres ne doivent pas en avoir.
    CHECK (
        (
            type = 'BUDGET'
            AND montant_centimes IS NOT NULL
            AND montant_centimes >= 0
            AND devise IS NOT NULL
            AND length(devise) = 3
        )
        OR
        (
            type IN ('ACTIVITE', 'DATE')
            AND montant_centimes IS NULL
            AND devise IS NULL
        )
    )
);


-- =====================================================
-- TABLE CHOIX
-- =====================================================

CREATE TABLE choix (
    id_choix INTEGER PRIMARY KEY AUTOINCREMENT,

    id_participation INTEGER NOT NULL,
    id_proposition INTEGER NOT NULL,
    id_evenement INTEGER NOT NULL,

    FOREIGN KEY (id_participation, id_evenement)
        REFERENCES participation(id_participation, id_evenement)
        ON DELETE CASCADE,

    FOREIGN KEY (id_proposition, id_evenement)
        REFERENCES proposition(id_proposition, id_evenement)
        ON DELETE CASCADE,

    -- Une proposition ne peut être choisie qu'une fois
    -- par une même participation.
    UNIQUE (id_participation, id_proposition)
);


-- =====================================================
-- INDEX COMPLEMENTAIRES
-- =====================================================

CREATE INDEX index_participation_evenement
ON participation(id_evenement);

CREATE INDEX index_proposition_evenement
ON proposition(id_evenement);

CREATE INDEX index_choix_participation
ON choix(id_participation);

CREATE INDEX index_choix_proposition
ON choix(id_proposition);


-- =====================================================
-- TRIGGERS : CREATION DE L'EVENEMENT
-- =====================================================

-- Un participant ordinaire ne peut rejoindre un événement
-- avant que sa création soit terminée.

CREATE TRIGGER verifier_creation_participation
BEFORE INSERT ON participation
WHEN NEW.role = 'PARTICIPANT'
AND (
    SELECT creation_terminee
    FROM evenement
    WHERE id_evenement = NEW.id_evenement
) = 0
BEGIN
    SELECT RAISE(ABORT, 'La creation de cet evenement n est pas terminee.');
END;


-- Vérification des conditions de création au moment
-- où creation_terminee passe de 0 à 1.

CREATE TRIGGER verifier_fin_creation_evenement
BEFORE UPDATE OF creation_terminee ON evenement
WHEN OLD.creation_terminee = 0
AND NEW.creation_terminee = 1
BEGIN

    SELECT CASE
        WHEN (
            SELECT COUNT(*)
            FROM participation
            WHERE id_evenement = NEW.id_evenement
              AND role = 'ORGANISATEUR'
        ) != 1
        THEN RAISE(ABORT, 'Un evenement doit avoir exactement un organisateur.')
    END;

    SELECT CASE
        WHEN NOT EXISTS (
            SELECT 1 FROM proposition
            WHERE id_evenement = NEW.id_evenement
              AND type = 'ACTIVITE'
        )
        THEN RAISE(ABORT, 'Il faut au moins une proposition ACTIVITE.')
    END;

    SELECT CASE
        WHEN NOT EXISTS (
            SELECT 1 FROM proposition
            WHERE id_evenement = NEW.id_evenement
              AND type = 'DATE'
        )
        THEN RAISE(ABORT, 'Il faut au moins une proposition DATE.')
    END;

    SELECT CASE
        WHEN NOT EXISTS (
            SELECT 1 FROM proposition
            WHERE id_evenement = NEW.id_evenement
              AND type = 'BUDGET'
        )
        THEN RAISE(ABORT, 'Il faut au moins une proposition BUDGET.')
    END;

END;


-- =====================================================
-- TRIGGERS : IMMUTABILITE DES PROPOSITIONS
-- =====================================================

-- Une fois la création terminée, on ne peut plus ajouter
-- de proposition.

CREATE TRIGGER bloquer_ajout_proposition
BEFORE INSERT ON proposition
WHEN (
    SELECT creation_terminee
    FROM evenement
    WHERE id_evenement = NEW.id_evenement
) = 1
BEGIN
    SELECT RAISE(ABORT, 'Les propositions sont verrouillees.');
END;


-- Une fois la création terminée, on ne peut plus modifier
-- les propositions.

CREATE TRIGGER bloquer_modification_proposition
BEFORE UPDATE ON proposition
WHEN (
    SELECT creation_terminee
    FROM evenement
    WHERE id_evenement = OLD.id_evenement
) = 1
BEGIN
    SELECT RAISE(ABORT, 'Les propositions sont verrouillees.');
END;


-- =====================================================
-- TRIGGERS : EVENEMENT CONFIRME
-- =====================================================

-- Impossible de confirmer un événement dont la création
-- n'est pas terminée.

CREATE TRIGGER verifier_confirmation_evenement
BEFORE UPDATE OF statut_evenement ON evenement
WHEN NEW.statut_evenement = 'CONFIRME'
AND OLD.statut_evenement = 'EN_PREPARATION'
BEGIN

    SELECT CASE
        WHEN NEW.creation_terminee = 0
        THEN RAISE(ABORT, 'La creation de l evenement doit etre terminee.')
    END;

    SELECT CASE
        WHEN NOT EXISTS (
            SELECT 1
            FROM participation
            WHERE id_evenement = NEW.id_evenement
              AND role = 'ORGANISATEUR'
        )
        THEN RAISE(ABORT, 'Un organisateur est obligatoire.')
    END;

END;


-- Un événement confirmé ne peut pas repasser en préparation.

CREATE TRIGGER bloquer_retour_preparation
BEFORE UPDATE OF statut_evenement ON evenement
WHEN OLD.statut_evenement = 'CONFIRME'
AND NEW.statut_evenement != 'CONFIRME'
BEGIN
    SELECT RAISE(ABORT, 'Un evenement confirme ne peut plus etre modifie.');
END;


-- =====================================================
-- TRIGGERS : PARTICIPATIONS
-- =====================================================

-- Un participant ne peut rejoindre un événement confirmé.

CREATE TRIGGER bloquer_nouvelle_participation
BEFORE INSERT ON participation
WHEN (
    SELECT statut_evenement
    FROM evenement
    WHERE id_evenement = NEW.id_evenement
) = 'CONFIRME'
BEGIN
    SELECT RAISE(ABORT, 'Cet evenement est deja confirme.');
END;


-- =====================================================
-- TRIGGERS : CHOIX ET VOTES
-- =====================================================

-- Interdire les choix sur un événement confirmé.

CREATE TRIGGER bloquer_ajout_choix
BEFORE INSERT ON choix
WHEN (
    SELECT statut_evenement
    FROM evenement
    WHERE id_evenement = NEW.id_evenement
) = 'CONFIRME'
BEGIN
    SELECT RAISE(ABORT, 'Les votes sont verrouilles.');
END;


CREATE TRIGGER bloquer_suppression_choix
BEFORE DELETE ON choix
WHEN (
    SELECT statut_evenement
    FROM evenement
    WHERE id_evenement = OLD.id_evenement
) = 'CONFIRME'
BEGIN
    SELECT RAISE(ABORT, 'Les votes sont verrouilles.');
END;


CREATE TRIGGER bloquer_modification_choix
BEFORE UPDATE ON choix
WHEN (
    SELECT statut_evenement
    FROM evenement
    WHERE id_evenement = OLD.id_evenement
) = 'CONFIRME'
OR (
    SELECT statut_evenement
    FROM evenement
    WHERE id_evenement = NEW.id_evenement
) = 'CONFIRME'
BEGIN
    SELECT RAISE(ABORT, 'Les votes sont verrouilles.');
END;


-- Un participant ne peut sélectionner qu'un seul budget.

CREATE TRIGGER limiter_budget
BEFORE INSERT ON choix
WHEN (
    SELECT type
    FROM proposition
    WHERE id_proposition = NEW.id_proposition
) = 'BUDGET'
AND EXISTS (
    SELECT 1
    FROM choix c
    JOIN proposition p
      ON p.id_proposition = c.id_proposition
    WHERE c.id_participation = NEW.id_participation
      AND p.type = 'BUDGET'
)
BEGIN
    SELECT RAISE(ABORT, 'Un seul budget peut etre selectionne.');
END;


-- Toute modification d'un choix invalide la validation
-- précédente du vote.

CREATE TRIGGER invalider_vote_apres_ajout
AFTER INSERT ON choix
BEGIN
    UPDATE participation
    SET vote_valide = 0
    WHERE id_participation = NEW.id_participation;
END;


CREATE TRIGGER invalider_vote_apres_suppression
AFTER DELETE ON choix
BEGIN
    UPDATE participation
    SET vote_valide = 0
    WHERE id_participation = OLD.id_participation;
END;


CREATE TRIGGER invalider_vote_apres_modification
AFTER UPDATE ON choix
BEGIN
    UPDATE participation
    SET vote_valide = 0
    WHERE id_participation IN (
        OLD.id_participation,
        NEW.id_participation
    );
END;


-- Vérifier qu'un vote respecte les conditions avant
-- d'autoriser sa validation.

CREATE TRIGGER verifier_validation_vote
BEFORE UPDATE OF vote_valide ON participation
WHEN NEW.vote_valide = 1
AND OLD.vote_valide = 0
BEGIN

    SELECT CASE
        WHEN (
            SELECT statut_evenement
            FROM evenement
            WHERE id_evenement = NEW.id_evenement
        ) != 'EN_PREPARATION'
        THEN RAISE(ABORT, 'Cet evenement est confirme.')
    END;

    SELECT CASE
        WHEN NOT EXISTS (
            SELECT 1
            FROM choix c
            JOIN proposition pr
              ON pr.id_proposition = c.id_proposition
            WHERE c.id_participation = NEW.id_participation
              AND pr.type = 'ACTIVITE'
        )
        THEN RAISE(ABORT, 'Selectionnez au moins une activite.')
    END;

    SELECT CASE
        WHEN NOT EXISTS (
            SELECT 1
            FROM choix c
            JOIN proposition pr
              ON pr.id_proposition = c.id_proposition
            WHERE c.id_participation = NEW.id_participation
              AND pr.type = 'DATE'
        )
        THEN RAISE(ABORT, 'Selectionnez au moins une date.')
    END;

    SELECT CASE
        WHEN (
            SELECT COUNT(*)
            FROM choix c
            JOIN proposition pr
              ON pr.id_proposition = c.id_proposition
            WHERE c.id_participation = NEW.id_participation
              AND pr.type = 'BUDGET'
        ) != 1
        THEN RAISE(ABORT, 'Selectionnez exactement un budget.')
    END;

END;


-- =====================================================
-- VUE : ETAT AUTOMATIQUE DES VOTES
-- =====================================================

CREATE VIEW vue_etat_votes AS
SELECT
    pa.id_participation,
    pa.id_utilisateur,
    pa.id_evenement,
    pa.role,

    CASE
        WHEN pa.vote_valide = 1
        AND EXISTS (
            SELECT 1
            FROM choix c
            JOIN proposition pr
              ON pr.id_proposition = c.id_proposition
            WHERE c.id_participation = pa.id_participation
              AND pr.type = 'ACTIVITE'
        )
        AND EXISTS (
            SELECT 1
            FROM choix c
            JOIN proposition pr
              ON pr.id_proposition = c.id_proposition
            WHERE c.id_participation = pa.id_participation
              AND pr.type = 'DATE'
        )
        AND (
            SELECT COUNT(*)
            FROM choix c
            JOIN proposition pr
              ON pr.id_proposition = c.id_proposition
            WHERE c.id_participation = pa.id_participation
              AND pr.type = 'BUDGET'
        ) = 1
        THEN 'COMPLET'

        ELSE 'VIDE'
    END AS etat_vote

FROM participation pa;


-- =====================================================
-- VUE : RESULTATS PAR PROPOSITION
-- =====================================================

CREATE VIEW vue_resultats_votes AS
SELECT
    pr.id_evenement,
    pr.id_proposition,
    pr.type,
    pr.libelle,
    pr.montant_centimes,
    pr.devise,

    COUNT(
        CASE
            WHEN ev.etat_vote = 'COMPLET'
            THEN c.id_choix
        END
    ) AS nombre_votes

FROM proposition pr

LEFT JOIN choix c
    ON c.id_proposition = pr.id_proposition

LEFT JOIN vue_etat_votes ev
    ON ev.id_participation = c.id_participation

GROUP BY
    pr.id_evenement,
    pr.id_proposition,
    pr.type,
    pr.libelle,
    pr.montant_centimes,
    pr.devise;
