package main

import (
	"database/sql"
	"fmt"
	"time"

	_ "github.com/mattn/go-sqlite3"
)

type Job struct {
	ID         int64
	Payload    string
	Status     string
	Attempts   int
	MaxRetries int
	RunAt      time.Time
}

func InitDB(path string) (*sql.DB, error) {
	db, err := sql.Open("sqlite3", path)
	if err != nil {
		return nil, err
	}
	db.SetMaxOpenConns(1)

	schema := `
	CREATE TABLE IF NOT EXISTS jobs (
		id INTEGER PRIMARY KEY AUTOINCREMENT,
		payload TEXT NOT NULL,
		status TEXT NOT NULL DEFAULT 'pending',
		attempts INTEGER NOT NULL DEFAULT 0,
		max_retries INTEGER NOT NULL DEFAULT 3,
		run_at INTEGER NOT NULL
	);
	CREATE INDEX IF NOT EXISTS idx_jobs_poll ON jobs(status, run_at);
	`
	if _, err := db.Exec(schema); err != nil {
		db.Close()
		return nil, err
	}
	return db, nil
}

func EnqueueJob(db *sql.DB, payload string, maxRetries int) (int64, error) {
	now := time.Now().UTC().Unix()
	res, err := db.Exec(
		`INSERT INTO jobs (payload, status, attempts, max_retries, run_at) VALUES (?, 'pending', 0, ?, ?)`,
		payload, maxRetries, now,
	)
	if err != nil {
		return 0, err
	}
	return res.LastInsertId()
}

func ClaimNextJob(db *sql.DB) (*Job, error) {
	now := time.Now().UTC().Unix()
	tx, err := db.Begin()
	if err != nil {
		return nil, err
	}
	defer tx.Rollback()

	var job Job
	var runAtUnix int64
	err = tx.QueryRow(`
		SELECT id, payload, status, attempts, max_retries, run_at
		FROM jobs
		WHERE status = 'pending' AND run_at <= ?
		ORDER BY id ASC
		LIMIT 1
	`, now).Scan(&job.ID, &job.Payload, &job.Status, &job.Attempts, &job.MaxRetries, &runAtUnix)
	if err == sql.ErrNoRows {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}

	_, err = tx.Exec(`UPDATE jobs SET status = 'running' WHERE id = ? AND status = 'pending'`, job.ID)
	if err != nil {
		return nil, err
	}

	if err := tx.Commit(); err != nil {
		return nil, err
	}
	job.Status = "running"
	job.RunAt = time.Unix(runAtUnix, 0).UTC()
	return &job, nil
}

func CompleteJob(db *sql.DB, id int64) error {
	_, err := db.Exec(`UPDATE jobs SET status = 'completed' WHERE id = ?`, id)
	return err
}

func FailOrRetryJob(db *sql.DB, job *Job) error {
	nextAttempts := job.Attempts + 1
	if nextAttempts >= job.MaxRetries {
		_, err := db.Exec(`UPDATE jobs SET status = 'failed', attempts = ? WHERE id = ?`, nextAttempts, job.ID)
		return err
	}
	backoffSeconds := int64(1 << nextAttempts)
	nextRunAt := time.Now().UTC().Unix() + backoffSeconds
	_, err := db.Exec(
		`UPDATE jobs SET status = 'pending', attempts = ?, run_at = ? WHERE id = ?`,
		nextAttempts, nextRunAt, job.ID,
	)
	return fmt.Errorf("retrying job %d in %ds: %w", job.ID, backoffSeconds, err)
}
