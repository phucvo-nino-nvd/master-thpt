export function generateStaticParams() {
	return [{ id: 'view' }];
}

export default function Layout({ children }: { children: React.ReactNode }) {
	return children;
}
