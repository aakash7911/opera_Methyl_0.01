package main

import (
	"context"
	"database/sql"
	"errors"
	"log"
	"strings"
	"sync"
	"time"
)

type HandlerFunc func(ctx context.Context, payload string) error

func DefaultHandler(ctx context.Context, payload string) error {
	select {
	case <-ctx.Done():
		return ctx.Err()
	case <-time.After(150 * time.Millisecond):
	}
	if strings.HasPrefix(payload, "fail:") {
		return errors.New("simulated job error for payload: " + payload)
	}
	return nil
}

func StartWorkers(ctx context.Context, db *sql.DB, workerCount int, pollInterval time.Duration, handler HandlerFunc) *sync.WaitGroup {
	var wg sync.WaitGroup
	for i := 1; i <= workerCount; i++ {
		wg.Add(1)
		go func(workerID int) {
			defer wg.Done()
			ticker := time.NewTicker(pollInterval)
			defer ticker.Stop()

			for {
				select {
				case <-ctx.Done():
					return
				case <-ticker.C:
					job, err := ClaimNextJob(db)
					if err != nil {
						log.Printf("[worker %d] claim error: %v", workerID, err)
						continue
					}
					if job == nil {
						continue
					}

					log.Printf("[worker %d] running job %d (attempt %d/%d): %s",
						workerID, job.ID, job.Attempts+1, job.MaxRetries, job.Payload)

					if err := handler(ctx, job.Payload); err != nil {
						if retryErr := FailOrRetryJob(db, job); retryErr != nil {
							log.Printf("[worker %d] %v", workerID, retryErr)
						} else {
							log.Printf("[worker %d] job %d marked failed after %d attempts",
								workerID, job.ID, job.MaxRetries)
						}
						continue
					}

					if err := CompleteJob(db, job.ID); err != nil {
						log.Printf("[worker %d] complete error for job %d: %v", workerID, job.ID, err)
						continue
					}
					log.Printf("[worker %d] completed job %d", workerID, job.ID)
				}
			}
		}(i)
	}
	return &wg
}
