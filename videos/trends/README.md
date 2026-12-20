# pbi-agent v0.74.0 · Trends

10-second silent launch clip. The chart images show the real dashboard component with synthetic usage, not personal data. Edit the headlines, timeline and release label in `index.html`.

From `videos/trends`, with Node.js, FFmpeg and HyperFrames CLI 0.10.57 installed:

```sh
npm ci --ignore-scripts
hyperframes browser ensure
hyperframes check
hyperframes render --fps 30 -o ../trends.mp4
```
