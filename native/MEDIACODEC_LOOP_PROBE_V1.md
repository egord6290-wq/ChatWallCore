# MediaCodec Loop Probe V1

## Scope

This is a diagnostic-only experiment in ChatWallEngine. It does not replace or alter the production `VideoEngine` MediaPlayer path, Consumer integration, Native Core ABI, compositor, or existing GPU diagnostics.

The probe uses one `MediaExtractor`, one `MediaCodec` decoder, the existing Engine-owned `SurfaceTexture`, and the existing OES-to-RGBA conversion/frame-pump path.

## Loop strategy under test

1. Select the first video track and configure one decoder against the Engine-owned Surface.
2. Feed extractor samples in extractor order. Do not reorder compressed samples by presentation timestamp; H.264 B-frame dependencies make that unsafe.
3. When the extractor reaches the end, seek to the previous sync sample at the beginning of the track.
4. Verify that the seek landed on a video sync sample.
5. Increase the next pass's PTS base by the video track duration and continue feeding the same decoder.
6. Rewind at the loop boundary without queueing EOS and without calling `MediaCodec.flush()`.

The decoder therefore receives a continuing sequence of compressed access units, with presentation timestamps shifted onto a monotonic presentation timeline. The test measures decoder output and actual Engine frame-pump callbacks separately. The five-minute visual-soak mode also presents each converted RGBA frame through the diagnostic EGL Surface using the Engine renderer's existing `presentVideoSource` path; preview successes, failures, and maximum presentation interval are reported separately.

## Ownership and threading

- The probe is owned by ChatWallEngine and receives the renderer/source handle from ChatWallCore.
- MediaExtractor and MediaCodec are created, driven, stopped, and released by the probe.
- The output Surface wraps the Engine's existing SurfaceTexture; it is released before the video source is deleted.
- A dedicated HandlerThread receives frame-pump notifications for callback-gap measurement and requests serialized presentation of the converted RGBA texture to the diagnostic Surface.
- Teardown stops the frame pump, requests `quitSafely()`, and fully joins the callback thread before releasing its output Surface; a timed join is intentionally not accepted.
- Diagnostic logs remain in the bounded in-memory ring and Android Logcat; file persistence is disabled in the current diagnostic build.
- OES latching and RGBA conversion remain serialized on the existing renderer executor.
- Probe cancellation is registered before renderer lookup. Surface detach marks the renderer as closing, cancels the probe, and waits for codec, callback-thread, and output-Surface cleanup before taking the renderer registry lock and detaching EGL.
- Consumer does not see MediaExtractor, MediaCodec, Surface, or decoder buffers.

## Scope limits

- The probe decodes video only. Audio is not decoded, and this experiment makes no claim about seamless AAC looping.
- It requires a valid video-track `durationUs` and a sync sample at the seek target.
- It tests the first video track and relies on the device's MediaCodec implementation to accept a new sync-delimited pass without EOS/flush.
- A successful host build is not evidence that a device decoder supports this continuous-input pattern. Real-device validation remains mandatory.
- Closing the diagnostic window during a run cancels the probe; renderer teardown is serialized after decoder cleanup.
- The default visual-soak run lasts 300 seconds (five minutes) and keeps one decoder alive across repeated extractor rewinds. This is a bounded stress run, not an indefinite or thermal-certification test.
- A successful diagnostic run is not yet a production backend approval. Pause/resume, Surface/EGL recovery, format changes, audio, thermal behavior beyond the five-minute run, longer-duration stability, and device compatibility remain separate work.

## Required validation

Run the five-minute visual soak on the target Android device with a visibly moving MP4 (a static checkerboard only validates transport and is not sufficient for visual acceptance). Keep the diagnostic window open for the full run. Observe normal motion and multiple loop boundaries. Compare:

- decoded output frames and output PTS regressions;
- visible Engine EGL preview frames, preview failures, and maximum preview presentation interval;
- Engine frame-pump callback count;
- maximum SurfaceTexture callback gap and measured loop-boundary callback gap;
- Engine RGBA conversions and SurfaceTexture timestamp regressions;
- resource cleanup after the diagnostic closes.

The diagnostic must not modify the existing quick EGL auto-close check or the separate extended GPU regression.
