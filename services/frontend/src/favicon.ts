// 브라우저 탭의 스텔라 파비콘. 움직이지 않는 한 장(stella-00)만 건다(#365, 전에는 프레임을 돌려 움직였다 #178).
// 그림은 src/assets에 두어 번들에 포함한다(dev 서버, dist(Electron · 배포), 단일 html 빌드(data URI로 인라인) 모두에서 동작).
// 정적 아이콘(public/favicon.ico)은 index.html이 걸고, 스크립트가 돌면 이 링크가 그 위에 덮어 쓴다.
import stella from "./assets/favicon/stella-00.png";

const LINK_ID = "app-favicon";

/** 탭 파비콘을 스텔라 그림 한 장으로 건다. 여러 번 불러도 링크는 하나다. head 끝에 두어 index.html의 정적 아이콘보다 우선하게 한다 */
export function setFavicon(): void {
  if (typeof document === "undefined") return;
  let link = document.getElementById(LINK_ID) as HTMLLinkElement | null;
  if (!link) {
    link = document.createElement("link");
    link.id = LINK_ID;
    link.rel = "icon";
    link.type = "image/png";
    document.head.appendChild(link);
  }
  link.href = stella;
}
