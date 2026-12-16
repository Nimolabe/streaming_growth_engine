// ============================================================
//  Kleiner Client für obs-websocket v5 (in OBS Studio ab Version 28 eingebaut).
//  Protokoll: https://github.com/obsproject/obs-websocket/blob/master/docs/generated/protocol.md
//
//  Ablauf: Hello (op 0) → Identify (op 1, mit Anmeldung, falls OBS ein Passwort verlangt)
//  → Identified (op 2). Danach Ereignisse (op 5) und Anfragen (op 6 → Antwort op 7).
//  Das Passwort verlässt den Browser nie: An OBS geht nur die berechnete Antwort.
// ============================================================
import { OBS_CLOSE, OBS_EVENT_SUBSCRIPTIONS, obsAuthentication, obsUrl } from "./marker-core.js";

const CONNECT_TIMEOUT_MS = 8000;

/**
 * handlers:
 *   onReady({ obsVersion, websocketVersion, streaming })
 *   onScreenshot()                 – Tastenkürzel „Screenshot von Ausgabe erstellen“
 *   onStream(active)               – Stream in OBS gestartet/beendet
 *   onClose(code)                  – "auth" | "password-missing" | "version" | "unreachable" | "closed"
 */
export class ObsClient {
  constructor({ host, port, password }, handlers, WebSocketImpl = WebSocket) {
    this.url = obsUrl(host, port);
    this.password = password || "";
    this.handlers = handlers;
    this.WebSocketImpl = WebSocketImpl;
    this.socket = null;
    this.identified = false;
    this.requests = new Map();
    this.counter = 0;
    this.closedByUser = false;
    this.reason = null;
  }

  connect() {
    let socket;
    try {
      socket = new this.WebSocketImpl(this.url, "obswebsocket.json");
    } catch {
      queueMicrotask(() => this.finish("unreachable"));
      return;
    }
    this.socket = socket;
    this.timer = setTimeout(() => { if (!this.identified) { this.reason = "unreachable"; socket.close(); } }, CONNECT_TIMEOUT_MS);
    socket.addEventListener("message", (event) => { this.onMessage(event.data).catch(() => {}); });
    socket.addEventListener("close", (event) => {
      clearTimeout(this.timer);
      let reason = this.reason;
      if (!reason) {
        if (event.code === OBS_CLOSE.AUTH_FAILED) reason = this.password ? "auth" : "password-missing";
        else if (event.code === OBS_CLOSE.UNSUPPORTED_RPC) reason = "version";
        else reason = this.identified ? "closed" : "unreachable";
      }
      this.finish(reason);
    });
  }

  finish(reason) {
    const wasUser = this.closedByUser;
    this.identified = false;
    this.requests.forEach(({ reject }) => reject(new Error("closed")));
    this.requests.clear();
    if (!wasUser) this.handlers.onClose?.(reason);
  }

  close() {
    this.closedByUser = true;
    clearTimeout(this.timer);
    try { this.socket?.close(1000); } catch { /* schon zu */ }
  }

  send(op, d) {
    this.socket.send(JSON.stringify({ op, d }));
  }

  async onMessage(raw) {
    let message;
    try { message = JSON.parse(raw); } catch { return; }
    if (!message || typeof message !== "object") return;
    const d = message.d && typeof message.d === "object" ? message.d : {};
    if (message.op === 0) {
      this.hello = d;
      const identify = { rpcVersion: 1, eventSubscriptions: OBS_EVENT_SUBSCRIPTIONS };
      const auth = d.authentication;
      if (auth && typeof auth === "object") {
        if (!this.password) { this.reason = "password-missing"; this.socket.close(); return; }
        identify.authentication = await obsAuthentication(this.password, auth.salt, auth.challenge);
      }
      this.send(1, identify);
    } else if (message.op === 2) {
      this.identified = true;
      clearTimeout(this.timer);
      let streaming = null;
      try {
        const status = await this.request("GetStreamStatus");
        streaming = typeof status?.outputActive === "boolean" ? status.outputActive : null;
      } catch { streaming = null; }
      this.handlers.onReady?.({
        obsVersion: String(this.hello?.obsStudioVersion || ""),
        websocketVersion: String(this.hello?.obsWebSocketVersion || ""),
        streaming,
      });
    } else if (message.op === 5) {
      const data = d.eventData && typeof d.eventData === "object" ? d.eventData : {};
      if (d.eventType === "ScreenshotSaved") this.handlers.onScreenshot?.();
      else if (d.eventType === "StreamStateChanged" && typeof data.outputActive === "boolean") {
        this.handlers.onStream?.(data.outputActive);
      }
    } else if (message.op === 7) {
      const pending = this.requests.get(d.requestId);
      if (!pending) return;
      this.requests.delete(d.requestId);
      if (d.requestStatus?.result) pending.resolve(d.responseData || {});
      else pending.reject(new Error(String(d.requestStatus?.code || "request")));
    }
  }

  request(requestType, requestData) {
    const requestId = `sge-${++this.counter}`;
    return new Promise((resolve, reject) => {
      this.requests.set(requestId, { resolve, reject });
      setTimeout(() => {
        if (this.requests.delete(requestId)) reject(new Error("timeout"));
      }, CONNECT_TIMEOUT_MS);
      this.send(6, requestData ? { requestType, requestId, requestData } : { requestType, requestId });
    });
  }
}
