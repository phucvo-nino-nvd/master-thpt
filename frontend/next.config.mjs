const worker = process.env.WORKERS_BUILD === '1';
const nextConfig = {
	...(worker && { output: 'export', experimental: { cpus: 2 } }),
	reactStrictMode: true,
	env: {
		MOCK_ACCOUNT: process.env.MOCK_ACCOUNT ?? 'False',
	},
};

if (!worker) Object.assign(nextConfig, {
	experimental: { proxyTimeout: 10 * 60 * 1000 },
	async redirects() {
		return [{ source: '/knowledge_graph', destination: '/learning_path', permanent: true }];
	},
	async rewrites() {
		const target = (process.env.API_PROXY_TARGET || '').replace(/\/$/, '').replace(/\/api$/, '');
		if (!target) {
			throw new Error('API_PROXY_TARGET is not configured.');
		}
		return [{ source: '/api/:path*', destination: `${target}/api/:path*` }];
	},
});

export default nextConfig;
