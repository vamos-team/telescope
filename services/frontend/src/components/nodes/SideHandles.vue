<script setup lang="ts">
// 연결 점: 상·하·좌·우 4방향 자율 연결. 보이는 점은 왼쪽(tl)·오른쪽(sr)·위(tt)·아래(sb) 4변 중앙이고,
// 반대 방향 보조 점(hh)은 숨겨 두어 카드 상대 위치에 따라 가장 자연스러운 변으로 선이 자동 연결된다.
import { Handle, Position } from "@vue-flow/core";
</script>

<template>
  <Handle id="tl" type="target" :position="Position.Left" />
  <Handle id="sr" type="source" :position="Position.Right" />
  <Handle id="tt" type="target" :position="Position.Top" />
  <Handle id="sb" type="source" :position="Position.Bottom" />
  <Handle id="sl" class="hh" type="source" :position="Position.Left" :connectable="false" :connectable-start="false" :connectable-end="false" />
  <Handle id="tr" class="hh" type="target" :position="Position.Right" :connectable="false" :connectable-start="false" :connectable-end="false" />
  <Handle id="st" class="hh" type="source" :position="Position.Top" :connectable="false" :connectable-start="false" :connectable-end="false" />
  <Handle id="tb" class="hh" type="target" :position="Position.Bottom" :connectable="false" :connectable-start="false" :connectable-end="false" />
</template>
