#!/usr/bin/env node

/*!
 * ws: a node.js websocket client
 * Copyright(c) 2011 Einar Otto Stangvik <einaros@gmail.com>
 * MIT Licensed
 */

/**
 * Module dependencies.
 */

import { EventEmitter } from "events";
import readline from "readline";
import { program } from "commander";
import WebSocket, { WebSocketServer } from "ws";

/**
 * InputReader - processes console input
 */

class Console extends EventEmitter {
  constructor() {
    super();
    this.stdin = process.stdin;
    this.stdout = process.stdout;

    this.readlineInterface = readline.createInterface(this.stdin, this.stdout);

    this.readlineInterface.on("line", (data) => {
      this.emit("line", data);
    });
    this.readlineInterface.on("close", () => {
      this.emit("close");
    });

    this._resetInput = () => {
      this.clear();
    };
  }

  prompt() {
    this.readlineInterface.prompt();
  }

  print(msg, color) {
    this.clear();
    color = color || Console.Colors.Default;
    this.stdout.write(color + msg + Console.Colors.Default + "\n");
    this.prompt();
  }

  clear() {
    this.stdout.write("\x1b[2K\x1b[E");
  }

  pause() {
    this.stdin.on("keypress", this._resetInput);
  }

  resume() {
    this.stdin.removeListener("keypress", this._resetInput);
  }
}

Console.Colors = {
  Red: "\x1b[31m",
  Green: "\x1b[32m",
  Yellow: "\x1b[33m",
  Cyan: "\x1b[36m",
  Blue: "\x1b[34m",
  Default: "\x1b[39m",
};

function appendHeader(value, previous) {
  previous.push(value);
  return previous;
}

function into(obj, kvals) {
  kvals.forEach((kv) => {
    obj[kv[0]] = kv[1];
  });
  return obj;
}

function splitOnce(sep, str) {
  // sep can be either String or RegExp
  const tokens = str.split(sep);
  return [tokens[0], str.replace(sep, "").slice(tokens[0].length)];
}

/**
 * The actual application
 */

const version = "1.0";
program
  .version(version)
  .usage("[options] <url>")
  .option("-l, --listen <port>", "listen on port")
  .option("-c, --connect <url>", "connect to a websocket server")
  .option("-p, --protocol <version>", "optional protocol version")
  .option("-o, --origin <origin>", "optional origin")
  .option("--host <host>", "optional host")
  .option("-s, --subprotocol <protocol>", "optional subprotocol")
  .option("-n, --no-check", "Do not check for unauthorized certificates")
  .option(
    "-H, --header <header:value>",
    "Set an HTTP header. Repeat to set multiple. (--connect only)",
    appendHeader,
    [],
  )
  .option("--auth <username:password>", "Add basic HTTP authentication header. (--connect only)")
  .parse(process.argv);

const opts = program.opts();

if (opts.listen && opts.connect) {
  console.error("\x1b[33merror: use either --listen or --connect\x1b[39m");
  process.exit(-1);
} else if (opts.listen) {
  const wsConsole = new Console();
  wsConsole.pause();
  const options = {};
  if (opts.protocol) options.protocolVersion = opts.protocol;
  if (opts.origin) options.origin = opts.origin;
  if (opts.subprotocol) options.protocol = opts.subprotocol;
  if (!opts.check) options.rejectUnauthorized = opts.check;
  let ws = null;
  const wss = new WebSocketServer({ port: Number(opts.listen) }, () => {
    wsConsole.print(
      "listening on port " + opts.listen + " (press CTRL+C to quit)",
      Console.Colors.Green,
    );
    wsConsole.clear();
  });
  wsConsole.on("close", () => {
    if (ws) {
      try {
        ws.close();
      } catch (e) {}
    }
    process.exit(0);
  });
  wsConsole.on("line", (data) => {
    if (ws) {
      ws.send(data, { mask: false });
      wsConsole.prompt();
    }
  });
  wss.on("connection", (newClient) => {
    if (ws) {
      // limit to one client
      newClient.terminate();
      return;
    }
    ws = newClient;
    wsConsole.resume();
    wsConsole.prompt();
    wsConsole.print("client connected", Console.Colors.Green);
    ws.on("close", () => {
      wsConsole.print("disconnected", Console.Colors.Green);
      wsConsole.clear();
      wsConsole.pause();
      ws = null;
    });
    ws.on("error", (error) => {
      wsConsole.print("error: " + error.toString(), Console.Colors.Yellow);
    });
    ws.on("message", (data) => {
      wsConsole.print("< " + data.toString(), Console.Colors.Blue);
    });
  });
  wss.on("error", (error) => {
    wsConsole.print("error: " + error.toString(), Console.Colors.Yellow);
    process.exit(-1);
  });
} else if (opts.connect) {
  const wsConsole = new Console();
  const options = {};
  if (opts.protocol) options.protocolVersion = opts.protocol;
  if (opts.origin) options.origin = opts.origin;
  if (opts.subprotocol) options.protocol = opts.subprotocol;
  if (opts.host) options.host = opts.host;
  if (!opts.check) options.rejectUnauthorized = opts.check;
  const headers = into(
    {},
    (opts.header || []).map((s) => splitOnce(":", s)),
  );
  if (opts.auth) {
    headers["Authorization"] = "Basic " + Buffer.from(opts.auth).toString("base64");
  }
  options.headers = headers;
  const ws = new WebSocket(opts.connect, opts.subprotocol, options);
  ws.on("open", () => {
    wsConsole.print("connected (press CTRL+C to quit)", Console.Colors.Green);
    wsConsole.on("line", (data) => {
      ws.send(data, { mask: true });
      wsConsole.prompt();
    });
  });
  ws.on("close", () => {
    wsConsole.print("disconnected", Console.Colors.Green);
    wsConsole.clear();
    process.exit();
  });
  ws.on("error", (error) => {
    wsConsole.print("error: " + error.toString(), Console.Colors.Yellow);
    process.exit(-1);
  });
  ws.on("message", (data) => {
    wsConsole.print("< " + data.toString(), Console.Colors.Cyan);
  });
  wsConsole.on("close", () => {
    if (ws) {
      try {
        ws.close();
      } catch (e) {}
      process.exit();
    }
  });
} else {
  console.error("\x1b[33merror: use either --listen or --connect\x1b[39m");
  process.exit(-1);
}
