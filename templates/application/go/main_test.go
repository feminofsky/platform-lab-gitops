package main

import (
	"encoding/json"
	"net/http/httptest"
	"testing"
)

func TestHTTP(t *testing.T) {
	t.Setenv("REVISION", "test")
	h := handler()
	for _, path := range []string{"/", "/healthz", "/readyz", "/missing"} {
		w := httptest.NewRecorder()
		h.ServeHTTP(w, httptest.NewRequest("GET", path, nil))
		if path == "/missing" {
			if w.Code != 404 {
				t.Fatal(w.Code)
			}
			continue
		}
		var data map[string]string
		if w.Code != 200 || json.Unmarshal(w.Body.Bytes(), &data) != nil {
			t.Fatal(w.Body)
		}
		if path == "/" {
			if data["service"] != "__NAME__" || data["revision"] != "test" {
				t.Fatal(data)
			}
		} else if data["status"] != "ok" {
			t.Fatal(data)
		}
	}
}
