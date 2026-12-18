package main

import (
	"context"
	"fmt"
	"log"
	"os"
	"os/signal"
	"syscall"
	"time"
)

func main() {
	dbPath := "jobs.db"
	if envPath := os.Getenv("JOB_DB_PATH"); envPath != "" {
		dbPath = envPath
	}

	db, err := InitDB(dbPath)
	if err != nil {
		log.Fatalf("failed to initialize db: %v", err)
	}
	defer db.Close()

	samplePayloads := []string{
		"send-welcome-email:user_101",
		"fail:transient-webhook-timeout",
		"generate-monthly-report:2026-12",
		"resize-avatar:img_88",
	}
	for _, p := range samplePayloads {
		id, err := EnqueueJob(db, p, 3)
		if err != nil {
			log.Fatalf("failed to enqueue %q: %v", p, err)
		}
		fmt.Printf("enqueued job %d: %s\n", id, p)
	}

	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()

	wg := StartWorkers(ctx, db, 3, 200*time.Millisecond, DefaultHandler)

	select {
	case <-ctx.Done():
		log.Println("shutdown signal received, waiting for workers...")
	case <-time.After(6 * time.Second):
		log.Println("demo window finished, shutting down workers...")
		stop()
	}

	wg.Wait()
	log.Println("all workers stopped cleanly")
}
