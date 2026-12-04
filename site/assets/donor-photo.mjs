// Both WebGL viewers sample the same photographic exposure and top-left glTF UVs.
export async function loadDonorPhoto(gl, program, sampler, unit, url, current = () => true, useAlpha = false) {
  const image = new Image();
  image.src = url;
  await image.decode();
  if (!current() || gl.isContextLost()) return;
  const active = gl.getParameter(gl.ACTIVE_TEXTURE);
  gl.activeTexture(gl.TEXTURE0 + unit);
  gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
  const format = useAlpha ? gl.RGBA : gl.RGB;
  gl.texImage2D(gl.TEXTURE_2D, 0, format, format, gl.UNSIGNED_BYTE, image);
  gl.activeTexture(active);
  gl.useProgram(program);
  gl.uniform1i(gl.getUniformLocation(program, sampler), unit);
}
