'use client';

import { useAuth } from '@clerk/clerk-react';
import { redirect } from 'next/navigation';
import { useAccount } from '@/components/account-provider';
import { CamelLoading } from '@/components/camel-loading';
import { MOCK_ACCOUNT } from '@/shared/api/client';

export default function HomePage() {
	const { isLoaded, isSignedIn } = useAuth();
	const { account, loading } = useAccount();
	if (isLoaded && !isSignedIn && !MOCK_ACCOUNT) redirect('/onboarding');
	if (!isLoaded || loading) return <CamelLoading title="Đang tải hồ sơ…" />;
	redirect(account.role === 'teacher' ? '/teacher' : '/today');
}
