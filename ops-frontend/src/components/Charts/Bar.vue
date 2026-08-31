<template>
  <div :id="id" :class="className" :style="{height:height,width:width}" />
</template>

<script>
import * as echarts from 'echarts'
// import echarts from 'echarts'
import resize from './mixins/resize'

export default {
  mixins: [resize],
  props: {
    className: {
      type: String,
      default: 'chart'
    },
    id: {
      type: String,
      default: 'chart'
    },
    width: {
      type: String,
      default: '200px'
    },
    height: {
      type: String,
      default: '200px'
    },
    title: {
      type: String,
      default: '默认标题'
    },
    labels: {
      type: Array,
      default: function() { return [] }
    },
    values: {
      type: Array,
      default: function() { return [] }
    },
    rotate: {
      type: Number,
      default: 30
    }
  },
  data() {
    return {
      chart: null
    }
  },
  watch: {
    values: {
      // deep: true,
      handler(val) { this.initChart() }
    }
  },
  mounted() {
    this.initChart()
  },
  beforeDestroy() {
    if (!this.chart) {
      return
    }
    this.chart.dispose()
    this.chart = null
  },
  methods: {
    initChart() {
      // https://github.com/apache/echarts/issues/5920
      // dom 已经实例化过了，返回的是之前的实例，可以先 dispose 再重新实例化
      if (this.chart) {
        this.chart.dispose()
      }
      this.chart = echarts.init(document.getElementById(this.id))
      const option = {
        grid: {
          containLabel: true
        },
        title: {
          text: this.title,
          left: 'center'
        },
        legend: {
          top: '6%',
          left: 'left',
          data: [this.title] // 图例的数据数组。数组项通常为一个字符串，每一项代表一个系列的 name
        },
        tooltip: {
        },
        xAxis: {
          data: this.labels,
          axisLabel: {
            rotate: this.rotate // 刻度标签旋转的角度，在类目轴的类目标签显示不下的时候可以通过旋转防止标签之间重叠。旋转的角度从 -90 度到 90 度。
          }
        },
        yAxis: {},
        series: [
          {
            name: this.title,
            type: 'bar',
            data: this.values
          }
        ]
      }
      this.chart.setOption(option)
      this.chart.on('click', (params) => {
        // console.log('params =', params)
        this.$emit('itemClick', params)
      })
    }
  }
}
</script>
