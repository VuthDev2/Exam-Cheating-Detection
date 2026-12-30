/**
 * WebRTC helpers for the live camera feed.
 *
 * The student browser shares a direct video stream with a supervisor browser.
 * Signaling (offer, answer, ICE candidates) travels over the existing
 * monitoring WebSocket channel. If WebRTC is not available or fails, the
 * supervisor page keeps using the JPEG frame stream.
 */

const DEFAULT_ICE_SERVERS: RTCIceServer[] = [
  { urls: "stun:stun.l.google.com:19302" },
];

export function supportsWebRtc(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof window.RTCPeerConnection === "function"
  );
}

export function getIceServers(): RTCIceServer[] {
  const raw = process.env.NEXT_PUBLIC_WEBRTC_ICE_SERVERS;
  if (raw) {
    try {
      const parsed: unknown = JSON.parse(raw);
      if (Array.isArray(parsed) && parsed.length > 0) {
        return parsed as RTCIceServer[];
      }
    } catch {
      // Ignore invalid JSON and use the default server list.
    }
  }
  return DEFAULT_ICE_SERVERS;
}

export function createPeerId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `peer-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

/** Maximum number of viewer connections a student browser will stream to. */
export const MAX_WEBRTC_VIEWERS = 8;

/** Drop an ICE candidate if it is not a plain object. */
export function isCandidateInit(value: unknown): value is RTCIceCandidateInit {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
