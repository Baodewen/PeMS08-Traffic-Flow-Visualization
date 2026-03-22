# PeMS08 Traffic Flow Visualization

An interactive, single-file web visualization of the PeMS08 traffic dataset,
requiring no backend or installation — just open `index.html` in a browser.

## Live Demo

👉 [在线查看 / Open in Browser](https://baodewen.github.io/PeMS08-Traffic-Flow-Visualization/)

## Dataset

**PeMS08** (Performance Measurement System, District 8, California)
- 170 road sensors, 277 directed links
- Time range: 2016-07-01 ~ 2016-08-31
- 5-minute interval readings: traffic flow, speed, occupancy

Source: [LibCity](https://github.com/LibCity/Bigscity-LibCity) / [ASTGNN](https://github.com/guoshnBJTU/ASTGNN)

## Features

- **Force-directed graph** — nodes sized by flow, colored by speed (red→yellow→green)
- **Continuous multi-day playback** — animates across selected date range without manual switching
- **Flow particles** — moving dots on edges convey traffic direction and speed
- **Edge styling** — stroke color and width reflect real-time flow/speed
- **Node glow** — high-flow nodes highlighted with SVG filter
- **Interactive** — zoom/pan, drag nodes, click for per-node time-series charts
- **Self-contained** — single HTML file with all data embedded (~6 MB for 7 days)

## Usage

1. Install dependencies: `pip install pandas`
2. Edit `DATE_START` / `DATE_END` in `preprocess.py`
3. Run: `python preprocess.py`
4. Open `index.html` in any modern browser
