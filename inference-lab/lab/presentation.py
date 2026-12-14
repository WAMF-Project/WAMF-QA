"""Bounded, timestamped preview metadata. No object tracking or stale persistence."""

def overlay_for(video_id, acquired, results, now, session_id, generation, max_age=.6):
    """Newest earlier result from the same session/connection; empty means clear.

    Age is elapsed from decoded arrival, not camera capture. A live overlay is
    approximate, whereas inference mode explicitly pairs the exact source frame.
    """
    candidates = [r for r in results if r.get('session_id') == session_id and
                  r.get('connection_generation') == generation and
                  r['frame_id'] <= video_id and r['acquired_monotonic'] <= acquired]
    result = max(candidates, key=lambda r: r['frame_id']) if candidates else None
    age = now-result['acquired_monotonic'] if result else None
    valid = result is not None and 0 <= age <= max_age
    return dict(detections=result['detections'] if valid else [],
                detection_frame_id=result['frame_id'] if result else None,
                overlay_age_ms=age*1000 if age is not None else None,
                overlay_expired=bool(result and not valid), overlay_exact=False,
                overlay_max_age_ms=max_age*1000)
