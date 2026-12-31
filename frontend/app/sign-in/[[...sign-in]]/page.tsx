import { SignIn } from '@clerk/nextjs';
import { AuthShell } from '@/components/auth-shell';

export default function SignInPage() {
	return (
		<AuthShell title="Mừng bạn quay lại!" note="Đăng nhập để tiếp tục học hoặc quản lý lớp của bạn.">
			<SignIn signUpUrl="/sign-up" fallbackRedirectUrl="/" signUpFallbackRedirectUrl="/onboarding?step=role" />
		</AuthShell>
	);
}
