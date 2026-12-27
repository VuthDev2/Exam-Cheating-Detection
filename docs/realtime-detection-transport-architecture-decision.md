# Real-Time Frame Transport Architecture Decision

## 1. Current architecture and data flow

Frontend:

1. `getUserMedia` provides a video stream.
2. A canvas draws each frame.
3. `canvas.toBlob` creates a JPEG Blob.
4. `monitoringApi.submitFrame` uploads the Blob as multipart form data.
5. RT-3 backpressure allows at most one upload in flight and drops overlapping attempts.

Backend:

1. `submit_monitoring_frame` validates auth, MIME type, size, and JPEG content.
2. OpenCV decodes the JPEG.
3. The session worker's `submit_frame` serializes frame processing per worker.
4. `MonitoringEngine.process_frame` runs MediaPipe and OpenCV detection.
5. Detection records go to a bounded queue.
6. A delivery thread persists batches through SQLAlchemy.
7. Observation broadcasts use the existing WebSocket manager.

Ownership boundaries:

- Each monitoring session owns one `SessionEventWorker`.
- Each worker owns one `MonitoringEngine` and one bounded event queue.
- The registry owns worker lifecycle, shutdown, and failure reporting.
- The frontend owns capture timing and upload backpressure.

## 2. Option A — Existing HTTP uploads

Strengths:

- Request/response gives clear success and failure status.
- Existing auth and authorization checks apply directly.
- Frame validation already exists in the endpoint.
- Retry and recovery are straightforward on the client.
- The current backpressure policy is simple and bounded.
- Deployment is standard for FastAPI and Next.js.
- No persistent connection or socket lifecycle is required.

Weaknesses:

- Each frame pays HTTP request and response overhead.
- Multipart parsing and file handling add overhead.
- The client must manage polling-style scheduling.

Measured evidence:

- Full HTTP request median: 23.07 ms.
- Engine processing median: 4.45 ms.
- JPEG decode median: 4.60 ms.

## 3. Option B — WebSocket frame transport

Potential strengths:

- One persistent connection could reduce per-frame connection overhead.
- Binary frames can be sent directly.

Risks and costs:

- WebSocket auth and per-session authorization must be designed and tested.
- Backpressure and frame dropping must be reimplemented for binary messages.
- Reconnection and recovery become more complex.
- Worker ownership and cleanup must stay correct during reconnects.
- Horizontal scaling needs sticky sessions or a shared broker.
- Observation broadcasts already use WebSockets, but frame transport would add a second protocol path.

Measured evidence does not show that WebSocket would reduce the dominant processing time. Inference time is already much smaller than HTTP request time.

## 4. Option C — WebRTC

Potential strengths:

- Peer-to-peer media transport can reduce server network load in some cases.

Risks and costs:

- Server-side inference still requires receiving and decoding frames.
- The project samples periodic frames, not continuous media streams.
- WebRTC adds signaling, ICE, and media-server complexity.
- Auth, recovery, privacy review, and cleanup become harder.
- The added complexity is not justified by current measurements.

The project needs periodic frame sampling, not live media streaming.

## 5. Actual bottleneck assessment

Measured:

- JPEG decode: 4.60 ms median.
- Engine processing: 4.45 ms median.
- HTTP request: 23.07 ms median.
- Engine initialization: 314.28 ms one-time.

Unmeasured or only partially measured:

- Browser capture and canvas time.
- JPEG encoding time on the client.
- Network transfer time.
- HTTP parsing time.
- Event persistence time.
- CPU and memory use.
- Long-run queue depth and memory growth.

The largest measured gap is HTTP request overhead versus inference time. Inference itself is fast. The current system is not limited by MediaPipe throughput in the tested case.

Additional instrumentation needed:

- Client-side capture, encode, and upload timing.
- Server-side decode, validation, and response timing.
- Database persistence timing.
- Queue depth and delivery latency.
- CPU and memory sampling.
- Sustained multi-session load tests.

## 6. Worker architecture assessment

- One worker per session is simple and isolated.
- Per-worker frame serialization prevents concurrent MediaPipe access.
- Model initialization cost is about 314 ms per worker.
- Queue capacity is 256 records with batch size 16.
- Delivery retries and a bounded dead-letter store exist.
- Multi-process deployment would create separate workers and models per process.

Shared MediaPipe instances across sessions are not recommended because session isolation and thread safety would be at risk.

## 7. Privacy, reliability, and fairness

Current design preserves:

- No raw frame persistence by default.
- Auth and authorization checks on every frame.
- Bounded resource use through queue limits and backpressure.
- Explicit camera and network failure handling.
- Human review separate from automated observations.
- Session isolation.

Any transport change must preserve these properties.

## 8. Final recommendation

Recommended transport: HTTP.

HTTP should remain for the next development phase. The current architecture is simple, validated, authorized, and fast enough in the measured case. The measured HTTP overhead is higher than inference time, but there is no evidence that WebSocket or WebRTC would reduce total latency enough to justify their added complexity.

Specific HTTP optimizations justified by current evidence:

- Keep frame dimensions and JPEG quality stable unless measurements show a need to change them.
- Reuse or cache MediaPipe model initialization where safe.
- Add detailed server-side timing for decode, validation, inference, and persistence.
- Add sustained load tests before any capacity claim.

Conditions that would justify reconsidering WebSocket:

- Measured HTTP overhead becomes the dominant bottleneck under realistic load.
- Per-frame connection or TLS overhead is proven to limit throughput.
- A persistent connection is needed for bidirectional control beyond current broadcasts.

Conditions that would justify reconsidering WebRTC:

- The product needs continuous media streaming rather than periodic frames.
- Server-side inference is no longer required.
- A media-processing pipeline is justified by product requirements.

Additional benchmarks required:

- PostgreSQL persistence timing.
- Sustained multi-session load.
- CPU and memory sampling.
- Realistic frame sizes and network conditions.
- Client-side timing integration.

Risks and trade-offs:

- HTTP may have higher overhead than a persistent socket, but it is simpler and safer.
- WebSocket may reduce overhead but adds recovery and scaling complexity.
- WebRTC adds major operational complexity with no current need.

Proposed implementation sequence:

1. Add detailed backend timing instrumentation.
2. Run sustained PostgreSQL-backed load tests.
3. Review queue depth and memory under load.
4. Decide on HTTP optimizations from measured data.
5. Reassess transport only if evidence shows HTTP is the limiting factor.

Final verdict: HTTP RECOMMENDED.