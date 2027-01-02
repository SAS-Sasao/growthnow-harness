# 骨組みの例（HTTP の部品）

作り方の定義に `red.skeleton: true` のある部品で、試験より前に置く実装の例。決まりは `.claude/rules/build-definition.md` の「骨組み」にある。汎用版の試験が、この例を書いてあるまま動かしている。

## 何を返すか

| 叩く所 | 返す物 | 理由 |
|---|---|---|
| `alive.url`（例では `/health`） | `alive.expect`（200） | 起きないと、赤でなく環境の誤りになる |
| この機能の道筋（例では `/fee`） | 501 と、未実装の印（`red.marker`）を含む文 | 印があるときだけ、正しい赤と読む |
| ほかの道筋 | 404（印を入れない） | 道筋の打ち間違いが、未実装に見えないようにする |

- 印は、業務の関数が投げる。受け口は、例外を 501 に直すだけにする。中身を入れる時に、受け口を直さずに済む
- 印の文に渡された値を入れると、使っていない引数の点検で止まらない
- 止める合図（`SIGTERM`）で終わるようにする。終わらないと、試験の後に番号（ポート）が空かない
- 題は `feat: 骨組み <feature>`。業務の処理と値を書かない

## 例: TypeScript と Node

入口と定義は、`.claude/skills/env-setup/references/components.md` の「例: TypeScript と Node」にある。

#### `apps/api/src/main.ts`

```ts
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
```

#### `apps/api/src/fee.ts`

```ts
/** 預けた時間から料金を出す。 */
export function fee(hours: number): number {
  throw new Error(`GN_NOT_IMPLEMENTED: fee(${hours})`);
}
```
