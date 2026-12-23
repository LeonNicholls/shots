#!/bin/bash

# 1. Re-render 3D camera & style for shot_033 (changed from OTS 23mm to isolated MCU 50mm)
npx tsx src/cli.ts director render --movie-id fdec426a-3f15-40f1-8d3c-f30d52bf323a --shots shot_033 --force-render
npx tsx src/cli.ts director style --movie-id fdec426a-3f15-40f1-8d3c-f30d52bf323a --shots shot_033 --resolution 1K --force-render --image-model nano-banana-2

# 2. Re-run motion generation for the updated shots with empty-hand & cross-zone walk locks
npx tsx src/cli.ts director motion --movie-id fdec426a-3f15-40f1-8d3c-f30d52bf323a --shots shot_005,shot_010,shot_016,shot_017,shot_026,shot_033 --video-model ltx-2.5

# 3. Re-run rough-cut edit
npx tsx src/cli.ts director edit --movie-id fdec426a-3f15-40f1-8d3c-f30d52bf323a
