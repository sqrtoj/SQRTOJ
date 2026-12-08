// @ts-check
/**
 * @typedef {import("./types.js").Message} Message
 * @typedef {import("./types.js").WebSocketExtended} WebSocketExtended
 * @typedef {import("./types.js").IncomingMessageExtended} IncomingMessageExtended
 * @typedef {import("./types.js").ServerResponseExtended} ServerResponseExtended
 * @typedef {import("./types.js").WebSocketRawExtended} WebSocketRawExtended
 */
import { timingSafeEqual } from "crypto";
import { createServer } from "http";
import WebSocket, { WebSocketServer } from "ws";

import config from "./config.js";
import { Queue } from "./queue.js";

const wssReceiver = new WebSocketServer({
  host: config.get_host,
  port: config.get_port,
});
const wssSender = new WebSocketServer({
  host: config.post_host,
  port: config.post_port,
});

wssReceiver.on("error", (err) => {
  console.error("Receiver WebSocketServer error:", err);
});
wssSender.on("error", (err) => {
  console.error("Sender WebSocketServer error:", err);
});

/**
 * @type {Queue<Message>}
 */
const messages = new Queue();
/**
 * @type {Set<WebSocketExtended>}
 */
const followers = new Set();
/**
 * @type {Set<IncomingMessageExtended>}
 */
const pollers = new Set();
const maxQueue = config.max_queue || 50;
const maxFilter = config.max_filter || 100;
const maxBodySize = config.max_body_size || 4096;
const longPollTimeout = config.long_poll_timeout || 60000;
const configuredKey = config.key != null && config.key !== "" ? String(config.key) : null;
let messageId = Date.now();

/**
 * Safely send a JSON or string payload to a WebSocket client.
 * @param {import("ws").WebSocket} socket
 * @param {unknown} payload
 */
const sendSafe = (socket, payload) => {
  if (socket.readyState !== WebSocket.OPEN) {
    return false;
  }
  try {
    socket.send(typeof payload === "string" ? payload : JSON.stringify(payload));
    return true;
  } catch (err) {
    console.error("WebSocket send error:", err);
    return false;
  }
};

/**
 * @param {WebSocketExtended} client
 */
const messagesCatchUp = (client) => {
  messages.forEach((message) => {
    if (message.id > client.lastMessage) {
      client.gotMessage(message);
    }
  });
};

/**
 * Post a message.
 * @param {string} channel
 * @param {string} message
 * @returns
 */
const messagesPost = (channel, message) => {
  /**
   * @type {Message}
   */
  const resolvedMessage = {
    id: ++messageId,
    channel: channel,
    message: message,
  };
  messages.push(resolvedMessage);
  if (messages.length > maxQueue) {
    messages.pop();
  }
  followers.forEach((client) => {
    try {
      if (client.readyState === WebSocket.OPEN) {
        client.gotMessage(resolvedMessage);
      } else {
        followers.delete(client);
      }
    } catch (err) {
      console.error("Broadcast follower error:", err);
      followers.delete(client);
    }
  });
  pollers.forEach((request) => {
    try {
      request.gotMessage(resolvedMessage);
    } catch (err) {
      console.error("Broadcast poller error:", err);
      pollers.delete(request);
    }
  });
  return resolvedMessage.id;
};

wssReceiver.on("connection", (/** @type {WebSocketExtended} */ socket) => {
  socket.lastMessage = 0;
  socket.filter = Object.create(null);
  const commands = Object.assign(Object.create(null), {
    /**
     * @param {WebSocketRawExtended} request
     */
    start_msg(request) {
      const start =
        typeof request.start === "number" ||
        (typeof request.start === "string" && request.start.trim() !== "")
          ? Number(request.start)
          : NaN;
      if (!Number.isFinite(start)) {
        sendSafe(socket, {
          status: "error",
          code: "syntax-error",
          message: "syntax error",
        });
        return;
      }
      socket.lastMessage = start;
    },
    /**
     * @param {WebSocketRawExtended} request
     */
    set_filter(request) {
      /**
       * @type {Record<string, boolean>}
       */
      try {
        const filter = Object.create(null);
        if (
          Array.isArray(request.filter) &&
          request.filter.length > 0 &&
          request.filter.length <= maxFilter &&
          request.filter.every((channel) => {
            if (typeof channel !== "string") {
              return false;
            }
            filter[channel] = true;
            return true;
          })
        ) {
          socket.filter = filter;
          followers.add(socket);
          messagesCatchUp(socket);
        } else {
          throw new Error("invalid filter");
        }
      } catch (err) {
        sendSafe(socket, {
          status: "error",
          code: "invalid-filter",
          message: "invalid filter",
        });
      }
    },
  });

  socket.gotMessage = (message) => {
    if (socket.filter && message.channel in socket.filter) {
      sendSafe(socket, message);
    }
    socket.lastMessage = message.id;
  };

  socket.on("message", (/** @type {WebSocketRawExtended}*/ rawRequest) => {
    try {
      const text = rawRequest.toString();
      if (text.length > maxBodySize) {
        throw new Error("request entity too large");
      }
      const request = JSON.parse(text);
      if (!request || typeof request !== "object" || typeof request.command !== "string") {
        throw new Error("bad command");
      }
      request.command = request.command.replace(/-/g, "_");
      if (Object.hasOwn(commands, request.command)) {
        commands[request.command](request);
      } else {
        throw new Error("bad command");
      }
    } catch (err) {
      sendSafe(socket, {
        status: "error",
        code: "syntax-error",
        message: "syntax error",
      });
      return;
    }
  });

  socket.on("error", (err) => {
    console.error("Receiver socket error:", err);
    followers.delete(socket);
  });

  socket.on("close", () => {
    followers.delete(socket);
  });
});

wssSender.on("connection", (socket) => {
  let authenticated = configuredKey === null;

  const commands = Object.assign(Object.create(null), {
    /**
     * @param {WebSocketRawExtended} request
     * @returns
     */
    auth(request) {
      if (configuredKey === null) {
        authenticated = true;
        return {
          status: "success",
        };
      }
      if (typeof request.key !== "string") {
        return {
          status: "error",
          code: "invalid-key",
          message: "invalid key",
        };
      }
      const expectedBuf = Buffer.from(configuredKey, "utf8");
      const providedBuf = Buffer.from(request.key, "utf8");
      if (expectedBuf.length === providedBuf.length && timingSafeEqual(expectedBuf, providedBuf)) {
        authenticated = true;
        return {
          status: "success",
        };
      }
      return {
        status: "error",
        code: "invalid-key",
        message: "invalid key",
      };
    },
    /**
     * @param {WebSocketRawExtended} request
     * @returns
     */
    post(request) {
      if (typeof request.channel !== "string") {
        return {
          status: "error",
          code: "invalid-channel",
        };
      }
      return {
        status: "success",
        id: messagesPost(request.channel, request.message),
      };
    },
    last_msg() {
      return {
        status: "success",
        id: messageId,
      };
    },
  });

  socket.on("message", (/** @type {WebSocketRawExtended}*/ rawRequest) => {
    let request;
    try {
      request = JSON.parse(rawRequest.toString());
      if (!request || typeof request !== "object" || typeof request.command !== "string") {
        throw new Error("invalid request command");
      }
    } catch (err) {
      sendSafe(socket, {
        status: "error",
        code: "syntax-error",
        message: err.message,
      });
      return;
    }
    request.command = request.command.replace(/-/g, "_");
    if (!Object.hasOwn(commands, request.command)) {
      sendSafe(socket, {
        status: "error",
        code: "bad-command",
        message: "bad command: " + request.command,
      });
      return;
    }
    if (!authenticated && request.command !== "auth") {
      sendSafe(socket, {
        status: "error",
        code: "unauthenticated",
        message: "authentication required",
      });
      return;
    }
    sendSafe(socket, commands[request.command](request));
  });

  socket.on("error", (err) => {
    console.error("Sender socket error:", err);
  });
});

const httpServer = createServer(
  // @ts-expect-error We can't pass generics to `createServer`.
  (/** @type {IncomingMessageExtended} */ req, /** @type {ServerResponseExtended} */ res) => {
    let parts;
    try {
      parts = req.url ? new URL(req.url, "http://n") : undefined;
    } catch (err) {
      res.writeHead(400, { "Content-Type": "text/plain" });
      res.end("400 Bad Request");
      return;
    }

    if (!parts?.pathname.startsWith("/channels/")) {
      res.writeHead(404, { "Content-Type": "text/plain" });
      res.end("404 Not Found");
      return;
    }

    let decodedPath;
    try {
      decodedPath = decodeURI(parts.pathname);
    } catch (err) {
      res.writeHead(400, { "Content-Type": "text/plain" });
      res.end("400 Bad Request");
      return;
    }

    const channels = decodedPath.slice(10).split("|");
    if (channels.length == 1 && !channels[0].length) {
      res.writeHead(400, { "Content-Type": "text/plain" });
      res.end("400 Bad Request");
      return;
    }

    req.channels = Object.create(null);
    req.lastMessage = parseInt(parts.searchParams.get("last") || "0", 10);
    if (isNaN(req.lastMessage)) {
      req.lastMessage = 0;
    }

    channels.forEach((channel) => {
      req.channels[channel] = true;
    });

    /** @type {ReturnType<typeof setTimeout> | null} */
    let timeoutId = null;
    const cleanup = () => {
      pollers.delete(req);
      if (timeoutId !== null) {
        clearTimeout(timeoutId);
        timeoutId = null;
      }
    };

    res.on("close", cleanup);
    res.on("error", cleanup);

    req.gotMessage = (message) => {
      if (message.channel in req.channels) {
        cleanup();
        if (res.headersSent || res.writableEnded) {
          return true;
        }
        res.writeHead(200, { "Content-Type": "application/json" });
        res.end(JSON.stringify(message));
        return true;
      }
      return false;
    };
    let got = false;
    messages.forEach((message) => {
      if (!got && message.id > req.lastMessage) {
        got = req.gotMessage(message);
      }
    });
    if (!got && !res.headersSent && !res.writableEnded) {
      pollers.add(req);
      timeoutId = setTimeout(() => {
        timeoutId = null;
        pollers.delete(req);
        if (res.headersSent || res.writableEnded) {
          return;
        }
        res.writeHead(504, { "Content-Type": "application/json" });
        res.end('{"error": "timeout"}');
      }, longPollTimeout);
    }
  },
);

httpServer.on("error", (err) => {
  console.error("HTTP server error:", err);
});

httpServer.listen(config.http_port, config.http_host, () => {
  console.log(`Websocket daemon listening on http://${config.http_host}:${config.http_port}`);
});
