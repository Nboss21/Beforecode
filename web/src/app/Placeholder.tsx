import en from '../i18n/en.json';

export default function Placeholder({ notFound = false }: { notFound?: boolean }) {
  return <h1 className="p-4 text-2xl font-bold">{notFound ? en.notFound : en.comingSoon}</h1>;
}
