-- World DB, The Eye (550): move three inaccessible spawn slots 1 yard
-- together toward the walkable floor. Retain their Y and facing, and leave
-- spawn groups, composition, and the other nine slots unchanged.
UPDATE creature
SET position_x = CASE guid
    WHEN 5500036 THEN 505.446
    WHEN 5500114 THEN 506.014
    WHEN 5500115 THEN 504.468
END,
position_z = CASE guid
    WHEN 5500036 THEN 20.3001
    WHEN 5500114 THEN 20.4513
    WHEN 5500115 THEN 20.5034
END
WHERE map = 550 AND spawnMask = 1 AND id = 0 AND MovementType = 0
AND (
       (guid = 5500036 AND ABS(position_x - 504.446) < 0.001 AND ABS(position_y + 156.253) < 0.001 AND ABS(position_z - 21.6161) < 0.001)
    OR (guid = 5500114 AND ABS(position_x - 505.014) < 0.001 AND ABS(position_y + 159.059) < 0.001 AND ABS(position_z - 20.4535) < 0.001)
    OR (guid = 5500115 AND ABS(position_x - 503.468) < 0.001 AND ABS(position_y + 153.307) < 0.001 AND ABS(position_z - 20.5073) < 0.001)
);
