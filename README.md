# ClassCo

ClassCo is an independent teacher-first private teaching platform. The
backend foundation lives in [backend/](backend/README.md) and uses FastAPI,
PostgreSQL, SQLAlchemy 2.x, Pydantic 2, and Alembic. The Next.js frontend is
deferred until the backend API contract is stable.

The canonical product and architecture specifications are in
[classco_teacher_platform_spec/](classco_teacher_platform_spec/README.md).

## Backend development

Start PostgreSQL and the backend with `docker compose up --build postgres backend`.
The foundation API is available at `http://localhost:8000/api/v1/health`.
See [backend/README.md](backend/README.md) for local Python setup and checks.

## Frontend development

This repository also contains the Next.js workspace. Its existing development
commands remain available below.

## Getting Started

First, run the development server:

```bash
npm run dev
# or
yarn dev
# or
pnpm dev
# or
bun dev
```

Open [http://localhost:3000](http://localhost:3000) with your browser to see the result.

You can start editing the page by modifying `app/page.tsx`. The page auto-updates as you edit the file.

This project uses [`next/font`](https://nextjs.org/docs/app/building-your-application/optimizing/fonts) to automatically optimize and load [Geist](https://vercel.com/font), a new font family for Vercel.

## Learn More

To learn more about Next.js, take a look at the following resources:

- [Next.js Documentation](https://nextjs.org/docs) - learn about Next.js features and API.
- [Learn Next.js](https://nextjs.org/learn) - an interactive Next.js tutorial.

You can check out [the Next.js GitHub repository](https://github.com/vercel/next.js) - your feedback and contributions are welcome!

## Deploy on Vercel

The easiest way to deploy your Next.js app is to use the [Vercel Platform](https://vercel.com/new?utm_medium=default-template&filter=next.js&utm_source=create-next-app&utm_campaign=create-next-app-readme) from the creators of Next.js.

Check out our [Next.js deployment documentation](https://nextjs.org/docs/app/building-your-application/deploying) for more details.
