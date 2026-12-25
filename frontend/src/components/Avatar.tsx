import { Avatar as Frame, AvatarImage, AvatarFallback } from '@/components/ui/avatar';

export function Avatar({ src, large = false }: { src: string; large?: boolean }) {
  return (
    <Frame className={large ? 'size-20' : 'size-[34px]'}>
      <AvatarImage key={src} src={src} alt="" />
      <AvatarFallback aria-hidden="true">●</AvatarFallback>
    </Frame>
  );
}
