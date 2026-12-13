-- Restore recurring events whose legacy schedule expired on 2025-12-31.
-- MySQL DATETIME maximum date keeps recurring schedules open for server operation.
USE tbcmangos;

UPDATE game_event_time
SET end_time = '9999-12-31 23:59:59'
WHERE entry IN (1, 3, 4, 5, 6, 11, 16, 18, 19, 20, 21, 26, 27,
                29, 30, 31, 32, 57, 58, 59, 60, 61, 62, 86, 87)
  AND end_time = '2025-12-31 00:00:00';
