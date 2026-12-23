#!/bin/bash

curl -X POST http://127.0.0.1:8188/api/free -H "Content-Type: application/json" -d '{"unload_models": true, "free_memory": true}'
