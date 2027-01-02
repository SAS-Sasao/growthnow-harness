/** 貸しロッカーの料金を答える HTTP の受け口。 */
import { createServer, type IncomingMessage, type ServerResponse } from "node:http";
import { fee } from "./fee.ts";

const PORT = 18080;

/** JSON で答える。 */
function reply(response: ServerResponse, status: number, body: unknown): void {
  response.writeHead(status, { "content-type": "application/json; charset=utf-8" });
  response.end(JSON.stringify(body));
}

/** 道筋ごとに処理を分ける。 */
function handle(request: IncomingMessage, response: ServerResponse): void {
  const url = new URL(request.url ?? "/", `http://127.0.0.1:${PORT}`);
  if (request.method === "GET" && url.pathname === "/health") {
    reply(response, 200, { status: "ok" });
    return;
  }
  if (request.method === "GET" && url.pathname === "/fee") {
    reply(response, 200, { fee: fee(Number(url.searchParams.get("hours"))) });
    return;
  }
  reply(response, 404, { error: "not found" });
}

const server = createServer((request, response) => {
  try {
    handle(request, response);
  } catch (error) {
    reply(response, 501, { error: error instanceof Error ? error.message : "unknown" });
  }
});
process.on("SIGTERM", () => server.close(() => process.exit(0)));
server.listen(PORT, "127.0.0.1");
