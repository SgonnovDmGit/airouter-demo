package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"net/http"
	"os"
	"strings"
	"time"
)

func run() error {
	flag.Usage = func() {
		fmt.Fprintln(os.Stderr, "go run . [flags] catalog|chat")
		flag.PrintDefaults()
	}
	vendor := flag.String("vendor", "", "Vendor from the AIRouter catalog")
	model := flag.String("model", "", "Model name from the AIRouter catalog")
	prompt := flag.String("prompt", "Say hello in one sentence.", "Chat prompt")
	flag.Parse()
	key := os.Getenv("AIROUTER_CONSUMER_KEY")
	if key == "" {
		return errors.New("set AIROUTER_CONSUMER_KEY")
	}
	base := os.Getenv("AIROUTER_BASE_URL")
	if base == "" {
		base = "http://localhost:8080/v1"
	}
	base = strings.TrimRight(base, "/")

	var path, method string
	var body io.Reader
	switch flag.Arg(0) {
	case "catalog":
		method, path = http.MethodGet, "/models"
	case "chat":
		if *vendor == "" || *model == "" {
			return errors.New("chat requires -vendor and -model from the catalog")
		}
		method, path = http.MethodPost, "/chat/completions"
		payload, err := json.Marshal(map[string]any{
			"vendor": *vendor, "model": *model,
			"messages": []map[string]string{{"role": "user", "content": *prompt}},
		})
		if err != nil {
			return err
		}
		body = bytes.NewReader(payload)
	default:
		flag.Usage()
		return errors.New("select catalog or chat")
	}

	req, err := http.NewRequest(method, base+path, body)
	if err != nil {
		return err
	}
	req.Header.Set("Authorization", "Bearer "+key)
	if body != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	client := &http.Client{Timeout: 90 * time.Second}
	resp, err := client.Do(req)
	if err != nil {
		return err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return fmt.Errorf("%s %s: HTTP %d", method, path, resp.StatusCode)
	}
	var result struct {
		Models  json.RawMessage
		Choices []struct {
			Message struct{ Content string }
		}
	}
	if err := json.NewDecoder(resp.Body).Decode(&result); err != nil {
		return err
	}
	if method == http.MethodGet {
		output := json.NewEncoder(os.Stdout)
		output.SetIndent("", "  ")
		return output.Encode(result.Models)
	}
	if len(result.Choices) == 0 || result.Choices[0].Message.Content == "" {
		return errors.New("chat response has no text")
	}
	fmt.Println(result.Choices[0].Message.Content)
	return nil
}

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
