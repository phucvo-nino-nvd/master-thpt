import { SignIn } from '@/components/clerk-provider';
import { AuthShell } from '@/components/auth-shell';

export function generateStaticParams() {
	return [{ 'sign-in': [] }];
}

export default function SignInPage() {
	return (
		<AuthShell title="Mừng bạn quay lại!" note="Đăng nhập để tiếp tục học hoặc quản lý lớp của bạn.">
			<SignIn routing="path" path="/sign-in" signUpUrl="/sign-up" fallbackRedirectUrl="/" signUpFallbackRedirectUrl="/onboarding?step=role" />
		</AuthShell>
	);
}
