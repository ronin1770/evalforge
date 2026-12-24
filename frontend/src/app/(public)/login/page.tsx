import { AuthForm } from '@/components/auth-form';
export default async function Login({ searchParams }: { searchParams: Promise<{ registered?: string }> }) {
  const { registered } = await searchParams;
  return <AuthForm mode="login" initialNotice={registered === '1' ? 'Account created. Sign in to continue.' : ''} />;
}
