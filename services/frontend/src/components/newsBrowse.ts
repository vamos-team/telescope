// 둘러보기 뉴스를 다시 불러올지(#612). 지난 watch 값이 아니라 마지막으로 불러온 회사 키와 비교한다:
// 탭·사이드바가 닫힌 사이 캔버스 회사가 바뀌어도 다시 열 때 새로 부른다. 결과가 비었거나 실패했으면 열 때마다 다시 부른다
export const needsNewsLoad = (key: string, loadedKey: string | null, hasNews: boolean, status: "" | "loading" | "error") =>
  key !== loadedKey || (!hasNews && status !== "loading");
