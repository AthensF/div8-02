import snowflake from "snowflake-sdk";
import { loadBackendEnv, requireEnv } from "./server-env";

type Row = Record<string, unknown>;

let connectionPromise: Promise<snowflake.Connection> | null = null;

function connect() {
  if (!connectionPromise) {
    loadBackendEnv();
    snowflake.configure({ logLevel: "ERROR" });
    const privateKey = process.env.SNOWFLAKE_PRIVATE_KEY?.replace(/\\n/g, "\n");
    const connection = snowflake.createConnection({
      account: requireEnv("SNOWFLAKE_ACCOUNT"),
      username: requireEnv("SNOWFLAKE_USER"),
      role: requireEnv("SNOWFLAKE_ROLE"),
      warehouse: requireEnv("SNOWFLAKE_WAREHOUSE"),
      database: "BOOTCAMP",
      schema: "STUDENT_MOMO98_DIV8",
      authenticator: "SNOWFLAKE_JWT",
      ...(privateKey
        ? { privateKey }
        : { privateKeyPath: requireEnv("SNOWFLAKE_PRIVATE_KEY_PATH") }),
      privateKeyPass: process.env.DBT_ENV_SECRET_SNOWFLAKE_PRIVATE_KEY_PASSPHRASE,
    });
    connectionPromise = new Promise((resolve, reject) => {
      connection.connect((error, conn) => (error ? reject(error) : resolve(conn)));
    });
    connectionPromise.catch(() => {
      connectionPromise = null;
    });
  }
  return connectionPromise;
}

export async function snowflakeQuery<T extends Row = Row>(sqlText: string, binds: unknown[] = []) {
  const conn = await connect();
  return new Promise<T[]>((resolve, reject) => {
    conn.execute({
      sqlText,
      binds: binds as never,
      complete(error, _statement, rows) {
        if (error) reject(error);
        else resolve((rows || []) as T[]);
      },
    });
  });
}
