import express, { type Application, type Request, type Response } from "express";
import cors from "cors";
import dotenv from "dotenv";
import { connectDb } from "./cloud/db/index.ts";
import { connectRedis } from "./cloud/redis/index.ts";
import routes from "./routes/index.ts";
import { warmExternalResumeService } from "./routes/resumeCreation.ts";

dotenv.config();

if (!process.env.PORT) {
  throw new Error("Missing environment variable: PORT");
}

const PORT = Number(process.env.PORT);
const app: Application = express();

app.use(cors());
app.use(express.json({ limit: "5mb" }));
app.use(express.urlencoded({ extended: true, limit: "5mb" }));

app.get("/health", (_req: Request, res: Response) => {
  res.status(200).json({ status: "OK", timestamp: new Date().toISOString() });
});

app.use("/api", routes);

try {
  await connectDb();
  await connectRedis();
  app.listen(PORT, () => {
    console.log(`Server is successfully running on port ${PORT}`);
    warmExternalResumeService();
  });
} catch (error) {
  console.error("Server failed to start:", error);
  process.exit(1);
}